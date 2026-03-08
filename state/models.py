"""
Core domain data structures shared across all subgraphs.
ResourceLease, CityEvent, and AgentBid are the primary types.
"""
from datetime import datetime, timedelta, timezone
from typing import Optional
from typing_extensions import TypedDict


class ResourceLease(TypedDict):
    """An active resource allocation grant held by a domain agent."""

    resource_id: str        # e.g. 'power_zone_4', 'intersection_A7'
    holder_agent: str       # agent holding the lease
    holder_zone_id: str     # city zone benefiting from the lease
    priority_level: int     # 1=emergency, 2=high, 3=normal
    start_time: str         # ISO 8601 timestamp
    duration_minutes: int
    expires_at: str         # ISO 8601 timestamp — pre-computed expiry for O(1) check
    reason: str             # LLM-generated justification


def make_lease(
    resource_id: str,
    holder_agent: str,
    holder_zone_id: str,
    priority_level: int,
    duration_minutes: int,
    reason: str,
) -> ResourceLease:
    """Create a ResourceLease with pre-computed expires_at timestamp."""
    now = datetime.now(timezone.utc)
    expires_at = (now + timedelta(minutes=duration_minutes)).isoformat()
    return ResourceLease(
        resource_id=resource_id,
        holder_agent=holder_agent,
        holder_zone_id=holder_zone_id,
        priority_level=priority_level,
        start_time=now.isoformat(),
        duration_minutes=duration_minutes,
        expires_at=expires_at,
        reason=reason,
    )


def is_lease_expired(lease: ResourceLease) -> bool:
    """Return True if the lease has passed its expires_at timestamp."""
    expires_at_str = lease.get("expires_at", "")
    if not expires_at_str:
        # Legacy lease without expires_at — fall back to duration check
        return lease.get("duration_minutes", 60) <= 0
    try:
        expires_at = datetime.fromisoformat(expires_at_str)
        # Ensure timezone-aware comparison
        now = datetime.now(timezone.utc)
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        return now >= expires_at
    except ValueError:
        return False


class CityEvent(TypedDict):
    """A structured city event parsed from raw input."""

    event_id: str
    event_type: str         # 'weather' | 'accident' | 'gathering' | 'outage'
    severity: str           # 'low' | 'medium' | 'high' | 'critical'
    affected_zones: list[str]
    timestamp: str          # ISO 8601 timestamp
    raw_description: str


class AgentBid(TypedDict):
    """
    Full 5-layer bid submitted by a domain agent each negotiation round.

    Layer 1 — Identity
    Layer 2 — Resource request
    Layer 3 — Urgency & justification
    Layer 4 — Fairness context (from LTM ZoneResourceHistory)
    Layer 5 — City profile context (from LTM CityZoneProfile)
    """

    # --- Layer 1: Identity ---
    agent_id: str
    city_zone_id: str
    incident_id: str
    bid_round: int              # 1, 2, or 3

    # --- Layer 2: What Is Being Requested ---
    resources_requested: list[str]
    duration_minutes: int
    can_partial: bool
    fallback_resources: list[str]
    live_data_summary: str      # summary extracted from sensor tool results

    # --- Layer 3: Urgency ---
    priority_score: float       # 0.0–1.0, LLM-generated
    urgency_level: str          # 'routine' | 'elevated' | 'critical'
    justification: str
    impact_if_denied: str

    # --- Layer 4: Fairness Context (LTM ZoneResourceHistory) ---
    last_granted_ts: str        # ISO 8601 or 'never'
    days_since_last_grant: float
    denial_streak: int
    total_denials_last_90d: int
    total_grants_last_90d: int
    deprivation_score: float    # 0.0–1.0; higher = more historically deprived

    # --- Layer 5: City Profile Context (LTM CityZoneProfile) ---
    zone_population: int
    zone_revenue_tier: str      # 'low' | 'medium' | 'high'
    zone_revenue_annual_m: float
    infrastructure_age_years: int
    disaster_frequency_per_year: float
    disaster_types: list[str]
    peak_disaster_months: list[int]
    is_peak_disaster_month: bool
    critical_facilities: list[str]
    zone_vulnerability_index: float  # 0.0–1.0
