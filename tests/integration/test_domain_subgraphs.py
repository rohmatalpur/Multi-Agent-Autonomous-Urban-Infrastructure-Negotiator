"""
Integration tests for domain agent subgraphs.
Uses mocked LTM and LLM to test the subgraph flow end-to-end.
"""
import pytest
from unittest.mock import patch, MagicMock
from datetime import datetime, timezone


@pytest.mark.asyncio
@patch("subgraphs.domain.nodes.memory_retrieval.LTMStore")
@patch("subgraphs.domain.nodes.situation_analysis.ChatOpenAI")
@patch("subgraphs.domain.nodes.bid_formation.ChatOpenAI")
async def test_power_grid_subgraph_produces_valid_bid(
    mock_bid_llm, mock_analysis_llm, mock_ltm_cls
):
    """Power grid subgraph should produce a valid AgentBid when all components work."""
    from subgraphs.domain.power_grid import build_power_grid_subgraph

    # Mock LTM
    mock_ltm = MagicMock()
    mock_ltm.get_zone_profile.return_value = {
        "zone_id": "zone_alpha",
        "population": 85000,
        "revenue_tier": "low",
        "vulnerability_index": 0.67,
        "infrastructure_age_years": 38,
        "disaster_frequency_per_year": 4.2,
        "critical_facilities": ["Hospital"],
        "num_hospitals": 1,
        "revenue_annual_m": 42.5,
    }
    mock_ltm.get_zone_history.return_value = {
        "zone_id": "zone_alpha",
        "deprivation_score": 0.62,
        "consecutive_denials": 3,
        "days_since_last_grant": 25.0,
        "denials_last_90_days": 5,
        "grants_last_90_days": 1,
        "last_resource_granted": "backup_feeds",
    }
    mock_ltm.get_disaster_calendar.return_value = {
        "overall_risk_level": "high",
        "is_peak_storm_month": True,
        "is_peak_flood_month": False,
        "is_peak_heatwave_month": False,
    }
    mock_ltm.retrieve_past_outcomes.return_value = []
    mock_ltm_cls.return_value = mock_ltm

    # Mock analysis LLM (no tool calls)
    mock_analysis_response = MagicMock()
    mock_analysis_response.content = "Storm threatens zone_alpha. Backup feeds needed urgently."
    mock_analysis_response.tool_calls = []
    mock_analysis_llm.return_value.bind_tools.return_value.invoke.return_value = mock_analysis_response

    # Mock bid formation LLM (structured output)
    from subgraphs.domain.nodes.bid_formation import BidFormationOutput
    mock_bid_output = BidFormationOutput(
        resources_requested=["backup_feeds"],
        duration_minutes=120,
        can_partial=True,
        fallback_resources=["substations"],
        estimated_impact="Critical power restoration",
        priority_score=0.72,
        urgency_level="critical",
        justification="Hospital on backup power",
        impact_if_denied="Hospital loses power",
        supporting_ltm_refs=[],
    )
    mock_bid_llm.return_value.with_structured_output.return_value.invoke.return_value = mock_bid_output

    graph = build_power_grid_subgraph()

    initial_state = {
        "agent_id": "power_grid",
        "city_zone_id": "zone_alpha",
        "current_events": [{
            "event_id": "evt_001",
            "event_type": "weather",
            "severity": "high",
            "affected_zones": ["zone_alpha"],
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "raw_description": "Thunderstorm",
        }],
        "ltm_past_outcomes": [],
        "ltm_zone_profile": {},
        "ltm_zone_history": {},
        "ltm_disaster_calendar": {},
        "ltm_human_overrides": [],
        "situation_summary": "",
        "rbac_status": "",
        "rbac_permissions": [],
        "draft_bid": None,
        "bid_valid": False,
        "bid_retry_count": 0,
        "messages": [],
    }

    result = await graph.ainvoke(initial_state)

    assert result.get("bid_valid") is True
    assert result.get("draft_bid") is not None
    assert result["draft_bid"]["agent_id"] == "power_grid"
    assert result["draft_bid"]["urgency_level"] == "critical"
    assert result["draft_bid"]["deprivation_score"] == 0.62
