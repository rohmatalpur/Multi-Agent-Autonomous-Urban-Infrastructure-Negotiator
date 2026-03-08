"""
Mediator tools — used by the negotiation subgraph's bid_scoring_node.

These tools give the mediator LLM access to live city policy, equity indices,
and current resource availability — context that LTM retrieval alone cannot
provide.

Note: get_resource_availability needs active_leases context. The mediator
ToolNode is constructed with MEDIATOR_TOOLS_LIST. The active_leases are
available in NegotiationState and passed as context to the LLM prompt so
the LLM can reason about them; the tool independently queries RDBMS.
"""
from langchain_core.tools import tool

from memory.lease_registry import check_resource
from tools.base import MOCK_MODE, tool_error_handler


@tool
@tool_error_handler
def get_city_policy(policy_type: str) -> dict:
    """
    Retrieve current city policy for resource allocation decisions.

    Args:
        policy_type: Type of policy to retrieve — 'emergency_priority',
                     'equity_ordinance', 'resource_allocation_rules',
                     'peak_season_protocol'.

    Returns:
        Dict with policy_id, policy_text, effective_date,
        priority_tier (1=highest), applies_to list.
    """
    if MOCK_MODE:
        policies: dict[str, dict] = {
            "equity_ordinance": {
                "policy_id": "ORD-2021-017",
                "policy_text": (
                    "City Ordinance 2021-017: Any zone denied resources for 3 or more "
                    "consecutive rounds must receive priority consideration in subsequent "
                    "negotiations. Automatic escalation to human operator required if "
                    "denial streak reaches 3 during active emergency."
                ),
                "effective_date": "2021-07-01",
                "priority_tier": 1,
                "applies_to": ["all_zones"],
            },
            "emergency_priority": {
                "policy_id": "POL-2022-003",
                "policy_text": (
                    "Emergency services (fire, medical, search and rescue) automatically "
                    "receive Priority Tier 1 resource access during declared emergencies. "
                    "Override rights may be exercised by emergency agent without negotiation "
                    "when incident_severity=critical."
                ),
                "effective_date": "2022-03-15",
                "priority_tier": 1,
                "applies_to": ["emergency"],
            },
            "resource_allocation_rules": {
                "policy_id": "POL-2023-001",
                "policy_text": (
                    "Resources are allocated using a composite bid score: "
                    "Urgency (35%), Fairness/Deprivation (25%), Vulnerability (25%), "
                    "Precedent Alignment (15%). Ties resolved in favor of higher deprivation."
                ),
                "effective_date": "2023-01-01",
                "priority_tier": 2,
                "applies_to": ["all_agents"],
            },
            "peak_season_protocol": {
                "policy_id": "POL-2023-008",
                "policy_text": (
                    "During peak disaster months (flood: Oct-Dec, storm: Nov-Jan, "
                    "heatwave: Jun-Aug), vulnerability index receives a 10% boost "
                    "in the composite scoring formula for affected zones."
                ),
                "effective_date": "2023-06-01",
                "priority_tier": 2,
                "applies_to": ["all_zones"],
            },
        }
        return policies.get(policy_type, {
            "policy_id": "unknown",
            "policy_text": f"No policy found for type: {policy_type}",
            "effective_date": None,
            "priority_tier": 3,
            "applies_to": [],
        })
    raise NotImplementedError("Live policy database not configured. Set AUIN_MOCK_TOOLS=1.")


@tool
@tool_error_handler
def query_zone_equity_index(zone_id: str) -> dict:
    """
    Query the equity index for a city zone — a composite measure of
    historical resource access fairness over the past 12 months.

    Args:
        zone_id: City zone identifier.

    Returns:
        Dict with equity_score (0=most equitable, 1=most deprived),
        rank_among_zones, months_below_average, equity_flag (bool).
    """
    if MOCK_MODE:
        # Simulate varying equity conditions across zones
        equity_data: dict[str, dict] = {
            "power_grid_zone": {"equity_score": 0.62, "rank_among_zones": 2, "months_below_average": 7, "equity_flag": True},
            "traffic_zone":    {"equity_score": 0.38, "rank_among_zones": 4, "months_below_average": 3, "equity_flag": False},
            "emergency_zone":  {"equity_score": 0.71, "rank_among_zones": 1, "months_below_average": 9, "equity_flag": True},
            "events_zone":     {"equity_score": 0.44, "rank_among_zones": 3, "months_below_average": 4, "equity_flag": False},
            "weather_zone":    {"equity_score": 0.29, "rank_among_zones": 5, "months_below_average": 2, "equity_flag": False},
        }
        base = equity_data.get(zone_id, {
            "equity_score": 0.50,
            "rank_among_zones": 3,
            "months_below_average": 5,
            "equity_flag": False,
        })
        return {**base, "zone_id": zone_id, "source": "mock"}
    raise NotImplementedError("Live equity index API not configured. Set AUIN_MOCK_TOOLS=1.")


@tool
@tool_error_handler
def get_resource_availability(resource_id: str) -> dict:
    """
    Check current availability status of a specific resource.

    Args:
        resource_id: Resource identifier (e.g. 'power_zone_4', 'ambulance_unit_1').

    Returns:
        Dict with resource_id, is_available, current_holder (agent_id or null),
        lease_expires_at (ISO timestamp or null), capacity_remaining_pct.
    """
    # Always check the in-process lease registry first (works in both mock and live mode)
    active_lease = check_resource(resource_id)
    if active_lease is not None:
        return {
            "resource_id": resource_id,
            "is_available": False,
            "current_holder": active_lease["holder_agent"],
            "lease_expires_at": active_lease.get("expires_at"),
            "capacity_remaining_pct": 0.0,
            "maintenance_scheduled": False,
            "source": "lease_registry",
        }

    if MOCK_MODE:
        return {
            "resource_id": resource_id,
            "is_available": True,
            "current_holder": None,
            "lease_expires_at": None,
            "capacity_remaining_pct": 100.0,
            "maintenance_scheduled": False,
            "source": "mock",
        }
    raise NotImplementedError("Live resource availability API not configured. Set AUIN_MOCK_TOOLS=1.")
