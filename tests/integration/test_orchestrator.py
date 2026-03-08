"""
Integration tests for the orchestrator event ingestion and conflict detection.
"""
import pytest
from unittest.mock import patch, MagicMock
from datetime import datetime, timezone


@pytest.mark.asyncio
@patch("orchestrator.nodes.event_ingestion.ChatOpenAI")
async def test_event_ingestion_parses_storm(mock_llm):
    """Event ingestion should parse a storm alert into structured CityEvent."""
    from pydantic import BaseModel
    from orchestrator.nodes.event_ingestion import ParsedCityEvents
    from orchestrator.nodes.event_ingestion import event_ingestion_node

    mock_output = ParsedCityEvents(events=[
        {
            "event_type": "weather",
            "severity": "high",
            "affected_zones": ["zone_alpha", "zone_epsilon"],
            "raw_description": "Thunderstorm Category 2",
        }
    ])
    mock_llm.return_value.with_structured_output.return_value.invoke.return_value = mock_output

    state = {"raw_event_input": "Thunderstorm Category 2 hitting zone_alpha"}
    result = event_ingestion_node(state)

    assert len(result["parsed_events"]) == 1
    event = result["parsed_events"][0]
    assert event["event_type"] == "weather"
    assert event["severity"] == "high"
    assert "zone_alpha" in event["affected_zones"]
    assert "event_id" in event


def test_conflict_detector_activates_all_agents_on_critical():
    """Critical severity events should activate all domain agents."""
    from orchestrator.nodes.conflict_detector import conflict_detector_node

    state = {
        "parsed_events": [{
            "event_id": "evt_001",
            "event_type": "accident",
            "severity": "critical",
            "affected_zones": ["zone_beta"],
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "raw_description": "Critical accident",
        }]
    }
    result = conflict_detector_node(state)

    assert "emergency" in result["affected_agents"]
    assert "traffic" in result["affected_agents"]
    assert len(result["affected_agents"]) == 5  # All agents on critical


def test_conflict_detector_weather_activates_relevant_agents():
    """Weather events should activate weather and power_grid agents."""
    from orchestrator.nodes.conflict_detector import conflict_detector_node

    state = {
        "parsed_events": [{
            "event_id": "evt_002",
            "event_type": "weather",
            "severity": "medium",
            "affected_zones": ["zone_epsilon"],
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "raw_description": "Moderate storm",
        }]
    }
    result = conflict_detector_node(state)

    assert "weather" in result["affected_agents"]
    assert "power_grid" in result["affected_agents"]
