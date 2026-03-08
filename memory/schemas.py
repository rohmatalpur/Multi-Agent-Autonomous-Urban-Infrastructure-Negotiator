"""
LTM Record Type Schemas — the six types of long-term memory records.
These are stored in PostgreSQL (structured) and pgvector (semantic search).
"""
from typing import Optional
from typing_extensions import TypedDict


class CityZoneProfile(TypedDict):
    """
    Pre-seeded baseline facts about each city zone.
    Written at startup by system admin; read by all domain agents at subgraph entry.
    """

    zone_id: str
    zone_name: str
    population: int
    area_sq_km: float
    revenue_annual_M: float
    revenue_tier: str                       # 'low' | 'medium' | 'high'
    infrastructure_age_years: int
    primary_infrastructure_type: str        # e.g. 'mixed', 'industrial', 'residential'
    disaster_frequency_per_year: float
    disaster_types: list[str]               # e.g. ['flood', 'storm', 'heatwave']
    peak_disaster_months: list[int]         # 1-12
    worst_historical_disaster: str
    critical_facilities: list[str]          # e.g. ['Hospital A', 'Fire Station 3']
    num_hospitals: int
    num_schools: int
    num_emergency_stations: int
    vulnerability_index: float              # 0.0–1.0 (computed at seed time)


class ZoneResourceHistory(TypedDict):
    """
    Rolling 90-day grant/denial ledger per zone.
    Written after every resolution by zone_history_updater_node.
    Powers the deprivation score.
    """

    zone_id: str
    last_updated: str                       # ISO 8601 timestamp
    total_grants_lifetime: int
    total_denials_lifetime: int
    total_grants_last_90d: int
    total_denials_last_90d: int
    last_granted_ts: str                    # ISO 8601 or 'never'
    last_denied_ts: str                     # ISO 8601 or 'never'
    days_since_last_grant: float
    denial_streak: int                      # consecutive denials (resets on any grant)
    grant_streak: int                       # consecutive grants (resets on any denial)
    avg_grant_duration_min: float           # average lease duration when granted
    deprivation_score: float                # 0.0–1.0 (computed by deprivation.py)


class NegotiationOutcome(TypedDict):
    """
    Historical negotiation resolution record.
    Stored in pgvector with outcome_summary embedding for semantic retrieval.
    """

    outcome_id: str
    incident_id: str
    timestamp: str
    events_summary: str
    zones_involved: list[str]
    agents_involved: list[str]
    resources_contested: list[str]
    winner_by_resource: dict                # resource_id -> agent_id
    denied_agents: list[str]
    rounds_taken: int
    was_escalated: bool
    operator_overrode: bool
    deprivation_scores_at_resolution: dict  # zone_id -> deprivation_score
    fairness_outcome: str                   # 'equitable' | 'performance_prioritized' | 'escalated'
    outcome_summary: str                    # LLM-generated; this text gets embedded


class DisasterCalendar(TypedDict):
    """Monthly disaster risk data per zone. Written by admin or weather data pipeline."""

    zone_id: str
    month: int                              # 1–12
    year: int
    avg_flood_events: float
    avg_storm_events: float
    avg_heatwave_days: float
    avg_power_outage_hours: float
    is_peak_flood_month: bool
    is_peak_storm_month: bool
    is_peak_heatwave_month: bool
    overall_risk_level: str                 # 'low' | 'medium' | 'high' | 'critical'


class HumanOverrideDecision(TypedDict):
    """
    Operator decision record for a deadlocked negotiation.
    Stored in pgvector; used as few-shot precedent by the mediator.
    """

    override_id: str
    incident_id: str
    timestamp: str
    escalation_brief: str
    operator_decision: str
    operator_rationale: str
    resources_reallocated: dict             # resource_id -> agent_id
    outcome_fairness_rating: Optional[str] # 'fair' | 'pragmatic' | 'contested'


class IncidentPostmortem(TypedDict):
    """
    Lessons learned from deadlocked or failed negotiations.
    Written conditionally by postmortem_node.
    """

    postmortem_id: str
    incident_id: str
    timestamp: str
    failure_mode: str                       # 'deadlock' | 'timeout' | 'invalid_bids'
    root_cause_analysis: str
    recommendations: list[str]
    agents_involved: list[str]
    zones_involved: list[str]
