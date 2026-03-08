"""
Integration tests for the negotiation subgraph.
Tests full scoring + consensus cycle without DB.
"""
import pytest
from unittest.mock import patch, MagicMock


def make_test_bid(agent_id, zone_id, resources, priority, urgency, vulnerability, deprivation):
    return {
        "agent_id": agent_id,
        "city_zone_id": zone_id,
        "incident_id": "inc_test",
        "bid_round": 1,
        "resources_requested": resources,
        "duration_minutes": 60,
        "can_partial": True,
        "fallback_resources": [],
        "estimated_impact": "test impact",
        "priority_score": priority,
        "urgency_level": urgency,
        "justification": "test justification",
        "impact_if_denied": "test impact if denied",
        "supporting_ltm_refs": [],
        "last_resource_granted": "never",
        "days_since_last_grant": 10.0,
        "consecutive_denials": 0,
        "total_denials_last_90_days": 0,
        "total_grants_last_90_days": 0,
        "deprivation_score": deprivation,
        "zone_population": 50000,
        "zone_revenue_tier": "medium",
        "zone_revenue_annual_M": 100.0,
        "infrastructure_age_years": 20,
        "disaster_frequency_per_year": 1.0,
        "is_peak_disaster_month": False,
        "critical_facilities": [],
        "vulnerability_index": vulnerability,
    }


@pytest.mark.asyncio
@patch("subgraphs.negotiation.nodes.bid_scoring._generate_rationales")
async def test_consensus_resolves_clear_winner(mock_rationales):
    """When score gap is > threshold, consensus should allocate to winner."""
    mock_rationales.return_value = {
        "power_grid": {"composite_score": 0.72, "rank": 1, "rationale": ""},
        "events_mgmt": {"composite_score": 0.35, "rank": 2, "rationale": ""},
    }

    from subgraphs.negotiation.negotiation_graph import build_negotiation_subgraph

    graph = build_negotiation_subgraph()

    initial_state = {
        "agent_bids": [
            make_test_bid("power_grid", "zone_alpha", ["backup_feeds"], 0.72, "critical", 0.67, 0.62),
            make_test_bid("events_mgmt", "zone_delta", ["backup_feeds"], 0.35, "routine", 0.05, 0.0),
        ],
        "conflict_map": {},
        "scored_bids": {},
        "negotiation_round": 0,
        "negotiation_log": [],
        "active_leases": {},
        "zones_granted_this_round": [],
        "zones_denied_this_round": [],
        "escalation_required": False,
        "escalation_brief": None,
        "operator_decision": None,
        "resolution": None,
        "resolution_status": "pending",
        "messages": [],
    }

    result = await graph.ainvoke(initial_state)

    assert result["resolution_status"] == "resolved"
    allocations = result.get("resolution", {}).get("allocations", {})
    # power_grid should win backup_feeds
    assert allocations.get("backup_feeds") == "power_grid"
