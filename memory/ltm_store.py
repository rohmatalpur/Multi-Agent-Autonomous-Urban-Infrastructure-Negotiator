"""
LTMStore — Long-Term Memory store for the AUIN system.

Manages six record types across two backends:
  - PostgreSQL: CityZoneProfile, ZoneResourceHistory, DisasterCalendar
  - pgvector:   NegotiationOutcome, HumanOverrideDecision, IncidentPostmortem

All reads use caching where appropriate; all writes are transactional.
"""
import json
import time
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, Optional

import psycopg2
import psycopg2.extras
from langchain_openai import OpenAIEmbeddings

from config.settings import settings
from memory.deprivation import compute_deprivation_score
from memory.schemas import (
    CityZoneProfile,
    DisasterCalendar,
    HumanOverrideDecision,
    IncidentPostmortem,
    NegotiationOutcome,
    ZoneResourceHistory,
)


# Backward-compat alias: maps new zone names → old DB names so existing
# seeded data (zone_alpha, etc.) is still found after the rename.
_ZONE_ALIASES: dict[str, str] = {
    "power_grid_zone": "zone_alpha",
    "traffic_zone":    "zone_beta",
    "emergency_zone":  "zone_gamma",
    "events_zone":     "zone_delta",
    "weather_zone":    "zone_epsilon",
}


def _resolve_zone_id(zone_id: str) -> str:
    """Return the DB-stored zone_id, falling back to the old alias if needed."""
    return _ZONE_ALIASES.get(zone_id, zone_id)


def _normalize(obj: Any) -> Any:
    """
    Recursively convert psycopg2 Decimal values to float so that all
    dicts returned from the DB are JSON-serializable without a custom encoder.
    Also decodes JSON strings stored in list/dict columns.
    """
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, dict):
        return {k: _normalize(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_normalize(v) for v in obj]
    # psycopg2 may return JSON columns as strings — try to parse them
    if isinstance(obj, str):
        stripped = obj.strip()
        if stripped.startswith(("[", "{")):
            try:
                return _normalize(json.loads(stripped))
            except (json.JSONDecodeError, ValueError):
                pass
    return obj


# ── Process-level TTL cache ────────────────────────────────────────────────────
# Shared across all LTMStore instances in the same Python process.
# Avoids redundant DB queries and embedding API calls within a session.
_CACHE: dict[str, tuple[Any, float]] = {}  # key → (value, expiry_timestamp)

_TTL = {
    "profile": 600,    # zone profiles: stable, 10 min
    "history": 60,     # zone history: updates after resolution, 1 min
    "calendar": 3600,  # disaster calendar: very stable, 1 hour
    "outcomes": 120,   # past outcomes: semantic search, 2 min
    "overrides": 120,  # human overrides: semantic search, 2 min
}


def _cache_get(key: str) -> Optional[Any]:
    entry = _CACHE.get(key)
    if entry and time.monotonic() < entry[1]:
        return entry[0]
    return None


def _cache_set(key: str, value: Any, ttl_seconds: int) -> None:
    _CACHE[key] = (value, time.monotonic() + ttl_seconds)


def _cache_invalidate(prefix: str) -> None:
    """Invalidate all cache entries whose key starts with prefix."""
    for k in list(_CACHE.keys()):
        if k.startswith(prefix):
            del _CACHE[k]


class LTMStore:
    """
    Singleton-friendly LTM accessor.
    Instantiate once per process; connection is kept open.
    Uses a process-level TTL cache to avoid redundant DB/embedding calls.
    """

    def __init__(self) -> None:
        self._conn: Optional[psycopg2.extensions.connection] = None
        self._embeddings: Optional[OpenAIEmbeddings] = None

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @property
    def conn(self) -> psycopg2.extensions.connection:
        if self._conn is None or self._conn.closed:
            self._conn = psycopg2.connect(settings.postgres_url)
            self._conn.autocommit = False
        return self._conn

    @property
    def embeddings(self) -> OpenAIEmbeddings:
        if self._embeddings is None:
            self._embeddings = OpenAIEmbeddings(
                model=settings.embedding_model,
                openai_api_key=settings.openai_api_key,
            )
        return self._embeddings

    def _execute(self, sql: str, params: tuple = ()) -> list[dict]:
        with self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(sql, params)
            try:
                rows = cur.fetchall()
                return [_normalize(dict(r)) for r in rows]
            except psycopg2.ProgrammingError:
                return []

    def _execute_write(self, sql: str, params: tuple = ()) -> None:
        with self.conn.cursor() as cur:
            cur.execute(sql, params)
        self.conn.commit()

    # ------------------------------------------------------------------
    # CityZoneProfile
    # ------------------------------------------------------------------

    def get_zone_profile(self, zone_id: str) -> dict:
        """Retrieve the CityZoneProfile for a zone. Returns empty dict if not found."""
        cache_key = f"profile:{zone_id}"
        cached = _cache_get(cache_key)
        if cached is not None:
            return cached
        db_zone_id = _resolve_zone_id(zone_id)
        rows = self._execute(
            "SELECT * FROM city_zone_profiles WHERE zone_id = %s LIMIT 1",
            (db_zone_id,),
        )
        result = rows[0] if rows else {}
        _cache_set(cache_key, result, _TTL["profile"])
        return result

    def upsert_zone_profile(self, profile: CityZoneProfile) -> None:
        """Insert or update a CityZoneProfile record."""
        self._execute_write(
            """
            INSERT INTO city_zone_profiles (
                zone_id, zone_name, population, area_sq_km, revenue_annual_m,
                revenue_tier, infrastructure_age_years, primary_infrastructure_type,
                disaster_frequency_per_year, disaster_types, peak_disaster_months,
                worst_historical_disaster, critical_facilities, num_hospitals,
                num_schools, num_emergency_stations, vulnerability_index
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
            )
            ON CONFLICT (zone_id) DO UPDATE SET
                zone_name = EXCLUDED.zone_name,
                population = EXCLUDED.population,
                vulnerability_index = EXCLUDED.vulnerability_index
            """,
            (
                profile["zone_id"],
                profile["zone_name"],
                profile["population"],
                profile["area_sq_km"],
                profile.get("revenue_annual_m", profile.get("revenue_annual_M", 0.0)),
                profile["revenue_tier"],
                profile["infrastructure_age_years"],
                profile["primary_infrastructure_type"],
                profile["disaster_frequency_per_year"],
                json.dumps(profile["disaster_types"]),
                json.dumps(profile["peak_disaster_months"]),
                profile["worst_historical_disaster"],
                json.dumps(profile["critical_facilities"]),
                profile["num_hospitals"],
                profile["num_schools"],
                profile["num_emergency_stations"],
                profile["vulnerability_index"],
            ),
        )

    # ------------------------------------------------------------------
    # ZoneResourceHistory
    # ------------------------------------------------------------------

    def get_zone_history(self, zone_id: str) -> dict:
        """
        Retrieve ZoneResourceHistory and compute fresh deprivation score.

        DB columns use legacy names (consecutive_denials, grants_last_90_days, etc.).
        Returned dict uses v3 field names (denial_streak, total_grants_last_90d, etc.)
        so downstream nodes don't need to handle both.
        """
        cache_key = f"history:{zone_id}"
        cached = _cache_get(cache_key)
        if cached is not None:
            return cached
        db_zone_id = _resolve_zone_id(zone_id)
        rows = self._execute(
            "SELECT * FROM zone_resource_history WHERE zone_id = %s LIMIT 1",
            (db_zone_id,),
        )
        if not rows:
            # Return (and cache) default history for new zones using v3 field names
            result = {
                "zone_id": zone_id,
                "last_updated": datetime.now(timezone.utc).isoformat(),
                "total_grants_lifetime": 0,
                "total_denials_lifetime": 0,
                "total_grants_last_90d": 0,
                "total_denials_last_90d": 0,
                # legacy aliases kept for backwards compat
                "grants_last_90_days": 0,
                "denials_last_90_days": 0,
                "last_granted_ts": "never",
                "last_resource_granted": "never",
                "days_since_last_grant": 30.0,
                "denial_streak": 0,
                "consecutive_denials": 0,
                "grant_streak": 0,
                "last_denied_ts": "never",
                "avg_grant_duration_min": 0.0,
                "deprivation_score": compute_deprivation_score(30.0, 0, 0, 0),
            }
            _cache_set(cache_key, result, _TTL["history"])
            return result
        h = rows[0]
        # Map old DB column names → v3 field names (both kept for compat)
        h.setdefault("denial_streak", h.get("consecutive_denials", 0))
        h.setdefault("total_grants_last_90d", h.get("grants_last_90_days", 0))
        h.setdefault("total_denials_last_90d", h.get("denials_last_90_days", 0))
        h.setdefault("last_granted_ts", h.get("last_resource_granted", "never"))
        h.setdefault("grant_streak", 0)
        h.setdefault("last_denied_ts", "never")
        h.setdefault("avg_grant_duration_min", 0.0)
        # Recompute deprivation score live with v3 formula and new param names
        h["deprivation_score"] = compute_deprivation_score(
            days_since_last_grant=float(h.get("days_since_last_grant", 30.0)),
            denial_streak=int(h["denial_streak"]),
            denials_last_90d=int(h["total_denials_last_90d"]),
            grants_last_90d=int(h["total_grants_last_90d"]),
        )
        _cache_set(cache_key, h, _TTL["history"])
        return h

    def update_zone_history_after_resolution(
        self, zone_id: str, was_granted: bool, resource_id: str = "unknown"
    ) -> None:
        """Update rolling ledger after each negotiation resolution."""
        # Invalidate cached history so the next scenario sees updated deprivation scores
        _cache_invalidate(f"history:{zone_id}")
        now = datetime.now(timezone.utc)
        db_zone_id = _resolve_zone_id(zone_id)

        rows = self._execute(
            "SELECT * FROM zone_resource_history WHERE zone_id = %s", (db_zone_id,)
        )

        if not rows:
            # Create initial record (DB uses legacy column names)
            denial_streak = 0 if was_granted else 1
            grants_90 = 1 if was_granted else 0
            denials_90 = 0 if was_granted else 1
            deprivation = compute_deprivation_score(
                days_since_last_grant=30.0,
                denial_streak=denial_streak,
                denials_last_90d=denials_90,
                grants_last_90d=grants_90,
            )
            self._execute_write(
                """
                INSERT INTO zone_resource_history (
                    zone_id, last_updated, total_grants_lifetime, total_denials_lifetime,
                    grants_last_90_days, denials_last_90_days, last_resource_granted,
                    days_since_last_grant, consecutive_denials, deprivation_score
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    db_zone_id, now.isoformat(),
                    grants_90, denials_90,
                    grants_90, denials_90,
                    resource_id if was_granted else "never",
                    0.0 if was_granted else 1.0,
                    denial_streak,
                    deprivation,
                ),
            )
        else:
            h = rows[0]
            # Read using legacy DB column names
            cur_consec = int(h.get("consecutive_denials", 0))
            cur_grants = int(h.get("grants_last_90_days", 0))
            cur_denials = int(h.get("denials_last_90_days", 0))

            if was_granted:
                new_consec = 0
                new_grants = cur_grants + 1
                new_denials = cur_denials
                days_since = 0.0
                last_granted = resource_id
            else:
                new_consec = cur_consec + 1
                new_grants = cur_grants
                new_denials = cur_denials + 1
                days_since = float(h.get("days_since_last_grant", 0.0)) + 1.0
                last_granted = h.get("last_resource_granted", "never")

            deprivation = compute_deprivation_score(
                days_since_last_grant=days_since,
                denial_streak=new_consec,
                denials_last_90d=new_denials,
                grants_last_90d=new_grants,
            )
            self._execute_write(
                """
                UPDATE zone_resource_history SET
                    last_updated = %s,
                    total_grants_lifetime = total_grants_lifetime + %s,
                    total_denials_lifetime = total_denials_lifetime + %s,
                    grants_last_90_days = %s,
                    denials_last_90_days = %s,
                    last_resource_granted = %s,
                    days_since_last_grant = %s,
                    consecutive_denials = %s,
                    deprivation_score = %s
                WHERE zone_id = %s
                """,
                (
                    now.isoformat(),
                    1 if was_granted else 0,
                    0 if was_granted else 1,
                    new_grants,
                    new_denials,
                    last_granted,
                    days_since,
                    new_consec,
                    deprivation,
                    db_zone_id,
                ),
            )

    # ------------------------------------------------------------------
    # DisasterCalendar
    # ------------------------------------------------------------------

    def get_disaster_calendar(self, zone_id: str, month: int) -> dict:
        """Get disaster risk data for a zone in a given month."""
        cache_key = f"calendar:{zone_id}:{month}"
        cached = _cache_get(cache_key)
        if cached is not None:
            return cached
        db_zone_id = _resolve_zone_id(zone_id)
        rows = self._execute(
            "SELECT * FROM disaster_calendar WHERE zone_id = %s AND month = %s LIMIT 1",
            (db_zone_id, month),
        )
        if not rows:
            result = {
                "zone_id": zone_id,
                "month": month,
                "overall_risk_level": "low",
                "is_peak_flood_month": False,
                "is_peak_storm_month": False,
                "is_peak_heatwave_month": False,
            }
        else:
            result = rows[0]
        _cache_set(cache_key, result, _TTL["calendar"])
        return result

    # ------------------------------------------------------------------
    # NegotiationOutcome (pgvector)
    # ------------------------------------------------------------------

    def retrieve_past_outcomes(self, scenario: str, k: int = 5, zone_id: str = "") -> list[dict]:
        """
        Semantic similarity search over past NegotiationOutcome records.
        Returns the top-k most similar outcomes by embedding distance.
        Cache key uses zone_id so the same zone reuses results within the TTL.
        """
        cache_key = f"outcomes:{zone_id or scenario[:60]}:{k}"
        cached = _cache_get(cache_key)
        if cached is not None:
            return cached
        try:
            query_embedding = self.embeddings.embed_query(scenario)
            embedding_str = "[" + ",".join(str(v) for v in query_embedding) + "]"
            rows = self._execute(
                """
                SELECT outcome_id, incident_id, timestamp, events_summary,
                       zones_involved, agents_involved, resources_contested,
                       winner_by_resource, denied_agents, rounds_taken,
                       was_escalated, fairness_outcome, outcome_summary,
                       1 - (embedding <=> %s::vector) AS similarity
                FROM negotiation_outcomes
                ORDER BY embedding <=> %s::vector
                LIMIT %s
                """,
                (embedding_str, embedding_str, k),
            )
            _cache_set(cache_key, rows, _TTL["outcomes"])
            return rows
        except Exception:
            return []

    def store_outcome(self, outcome: NegotiationOutcome) -> None:
        """Embed and store a NegotiationOutcome record."""
        try:
            embedding = self.embeddings.embed_query(outcome["outcome_summary"])
            embedding_str = "[" + ",".join(str(v) for v in embedding) + "]"
            self._execute_write(
                """
                INSERT INTO negotiation_outcomes (
                    outcome_id, incident_id, timestamp, events_summary,
                    zones_involved, agents_involved, resources_contested,
                    winner_by_resource, denied_agents, rounds_taken,
                    was_escalated, operator_overrode,
                    deprivation_scores_at_resolution, fairness_outcome,
                    outcome_summary, embedding
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::vector
                )
                ON CONFLICT (outcome_id) DO NOTHING
                """,
                (
                    outcome.get("outcome_id", str(uuid.uuid4())),
                    outcome["incident_id"],
                    outcome["timestamp"],
                    outcome["events_summary"],
                    json.dumps(outcome["zones_involved"]),
                    json.dumps(outcome["agents_involved"]),
                    json.dumps(outcome["resources_contested"]),
                    json.dumps(outcome["winner_by_resource"]),
                    json.dumps(outcome["denied_agents"]),
                    outcome["rounds_taken"],
                    outcome["was_escalated"],
                    outcome.get("operator_overrode", False),
                    json.dumps(outcome.get("deprivation_scores_at_resolution", {})),
                    outcome["fairness_outcome"],
                    outcome["outcome_summary"],
                    embedding_str,
                ),
            )
        except Exception:
            self.conn.rollback()
            raise

    # ------------------------------------------------------------------
    # HumanOverrideDecision (pgvector)
    # ------------------------------------------------------------------

    def get_human_overrides(self, scenario: str, k: int = 3, zone_id: str = "") -> list[dict]:
        """Semantic retrieval of past human operator decisions as few-shot examples."""
        cache_key = f"overrides:{zone_id or scenario[:60]}:{k}"
        cached = _cache_get(cache_key)
        if cached is not None:
            return cached
        try:
            query_embedding = self.embeddings.embed_query(scenario)
            embedding_str = "[" + ",".join(str(v) for v in query_embedding) + "]"
            rows = self._execute(
                """
                SELECT override_id, incident_id, timestamp, escalation_brief,
                       operator_decision, operator_rationale, resources_reallocated,
                       outcome_fairness_rating
                FROM human_override_decisions
                ORDER BY embedding <=> %s::vector
                LIMIT %s
                """,
                (embedding_str, k),
            )
            _cache_set(cache_key, rows, _TTL["overrides"])
            return rows
        except Exception:
            return []

    def store_human_override(self, override: HumanOverrideDecision) -> None:
        """Embed and store an operator override decision."""
        try:
            text = f"{override['escalation_brief']} Decision: {override['operator_decision']}"
            embedding = self.embeddings.embed_query(text)
            embedding_str = "[" + ",".join(str(v) for v in embedding) + "]"
            self._execute_write(
                """
                INSERT INTO human_override_decisions (
                    override_id, incident_id, timestamp, escalation_brief,
                    operator_decision, operator_rationale, resources_reallocated,
                    outcome_fairness_rating, embedding
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::vector)
                ON CONFLICT (override_id) DO NOTHING
                """,
                (
                    override.get("override_id", str(uuid.uuid4())),
                    override["incident_id"],
                    override["timestamp"],
                    override["escalation_brief"],
                    override["operator_decision"],
                    override.get("operator_rationale", ""),
                    json.dumps(override.get("resources_reallocated", {})),
                    override.get("outcome_fairness_rating"),
                    embedding_str,
                ),
            )
        except Exception:
            self.conn.rollback()
            raise

    # ------------------------------------------------------------------
    # IncidentPostmortem (pgvector)
    # ------------------------------------------------------------------

    def store_postmortem(self, postmortem: IncidentPostmortem) -> None:
        """Store an incident postmortem record."""
        try:
            text = f"{postmortem['failure_mode']}: {postmortem['root_cause_analysis']}"
            embedding = self.embeddings.embed_query(text)
            embedding_str = "[" + ",".join(str(v) for v in embedding) + "]"
            self._execute_write(
                """
                INSERT INTO incident_postmortems (
                    postmortem_id, incident_id, timestamp, failure_mode,
                    root_cause_analysis, recommendations, agents_involved,
                    zones_involved, embedding
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::vector)
                ON CONFLICT (postmortem_id) DO NOTHING
                """,
                (
                    postmortem.get("postmortem_id", str(uuid.uuid4())),
                    postmortem["incident_id"],
                    postmortem["timestamp"],
                    postmortem["failure_mode"],
                    postmortem["root_cause_analysis"],
                    json.dumps(postmortem["recommendations"]),
                    json.dumps(postmortem["agents_involved"]),
                    json.dumps(postmortem["zones_involved"]),
                    embedding_str,
                ),
            )
        except Exception:
            self.conn.rollback()
            raise

    def close(self) -> None:
        if self._conn and not self._conn.closed:
            self._conn.close()
