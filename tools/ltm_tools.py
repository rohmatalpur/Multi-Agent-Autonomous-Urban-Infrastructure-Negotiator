"""
LangChain tools for LTM (Long-Term Memory) retrieval.

Bound to domain agents and the negotiation mediator to enable ReAct-style
memory lookups during bid formation and scoring.

Tools:
  - retrieve_similar_outcomes      — semantic search over past negotiations
  - get_zone_deprivation_history   — zone grant/denial ledger + deprivation score
  - get_human_override_precedents  — past operator decisions as few-shot examples
  - check_zone_profile             — city zone facts (population, vulnerability, facilities)
  - get_disaster_calendar_risk     — seasonal risk data for a zone
"""
from datetime import datetime

from langchain_core.tools import tool

from memory.ltm_store import LTMStore

# Lazily instantiated shared LTMStore
_ltm_store: LTMStore | None = None


def _get_ltm() -> LTMStore:
    global _ltm_store
    if _ltm_store is None:
        _ltm_store = LTMStore()
    return _ltm_store


@tool
def retrieve_similar_outcomes(scenario_description: str, k: int = 5) -> list[dict]:
    """
    Retrieve the most similar past negotiation outcomes from long-term memory.
    Use this to understand how similar city incidents were resolved previously.

    Args:
        scenario_description: Natural language description of the current incident.
        k: Number of past outcomes to retrieve (default 5).

    Returns:
        List of past NegotiationOutcome records ordered by similarity.
    """
    return _get_ltm().retrieve_past_outcomes(scenario_description, k=k)


@tool
def get_zone_deprivation_history(zone_id: str) -> dict:
    """
    Get the resource grant/denial history and deprivation score for a city zone.
    Higher deprivation scores mean the zone has been historically underserved.

    Args:
        zone_id: The city zone identifier (e.g. 'zone_alpha').

    Returns:
        ZoneResourceHistory dict with deprivation_score, consecutive_denials,
        days_since_last_grant, and 90-day grant/denial counts.
    """
    return _get_ltm().get_zone_history(zone_id)


@tool
def get_human_override_precedents(scenario: str, k: int = 3) -> list[dict]:
    """
    Retrieve past human operator override decisions as few-shot precedents.
    Use this when facing a deadlock to understand how operators have decided before.

    Args:
        scenario: Description of the current deadlock situation.
        k: Number of precedents to retrieve (default 3).

    Returns:
        List of HumanOverrideDecision records with operator_decision and rationale.
    """
    return _get_ltm().get_human_overrides(scenario, k=k)


@tool
def check_zone_profile(zone_id: str) -> dict:
    """
    Get the city zone profile including population, revenue tier, critical
    facilities, and vulnerability index.

    Args:
        zone_id: The city zone identifier (e.g. 'zone_alpha').

    Returns:
        CityZoneProfile dict with all zone baseline facts.
    """
    return _get_ltm().get_zone_profile(zone_id)


@tool
def get_disaster_calendar_risk(zone_id: str) -> dict:
    """
    Get the disaster risk data for a zone in the current month.
    Returns is_peak_flood_month, is_peak_storm_month, overall_risk_level.

    Args:
        zone_id: The city zone identifier.

    Returns:
        DisasterCalendar dict for the current month.
    """
    current_month = datetime.now().month
    return _get_ltm().get_disaster_calendar(zone_id, current_month)


