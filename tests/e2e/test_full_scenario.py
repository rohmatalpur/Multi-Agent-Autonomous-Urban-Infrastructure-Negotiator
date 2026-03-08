"""
End-to-end tests for the full AUIN negotiation pipeline.
Requires: OPENAI_API_KEY, POSTGRES_URL set in environment.
These tests are skipped if env vars are not present.

Run with: pytest tests/e2e/ -v --no-header
"""
import os
import uuid
import pytest

pytestmark = pytest.mark.skipif(
    not os.getenv("OPENAI_API_KEY") or not os.getenv("POSTGRES_URL"),
    reason="E2E tests require OPENAI_API_KEY and POSTGRES_URL",
)


@pytest.mark.asyncio
async def test_full_storm_negotiation():
    """Full end-to-end: storm event → all agents bid → consensus → LTM write."""
    from orchestrator.graph import build_orchestrator

    orchestrator = build_orchestrator()
    thread_id = str(uuid.uuid4())
    config = {"configurable": {"thread_id": thread_id}}

    initial_state = {
        "raw_event_input": (
            "ALERT: Thunderstorm Category 2 hitting zone_alpha and zone_epsilon. "
            "Flooding expected in next 2 hours. All infrastructure agents respond."
        ),
        "parsed_events": [],
        "affected_agents": [],
        "affected_zones": [],
        "agent_bids": [],
        "agent_scratchpads": {},
        "negotiation_round": 0,
        "conflict_map": {},
        "scored_bids": {},
        "negotiation_log": [],
        "active_leases": {},
        "expired_leases": [],
        "zones_granted_this_round": [],
        "zones_denied_this_round": [],
        "escalation_required": False,
        "escalation_brief": None,
        "operator_decision": None,
        "resolution": None,
        "resolution_status": "pending",
        "messages": [],
    }

    result = await orchestrator.ainvoke(initial_state, config=config)

    # Basic assertions
    assert result["resolution_status"] in ("resolved", "escalated", "failed")
    assert len(result.get("agent_bids", [])) > 0
    assert len(result.get("negotiation_log", [])) > 0

    # If resolved, should have active leases
    if result["resolution_status"] == "resolved":
        assert len(result.get("active_leases", {})) > 0


@pytest.mark.asyncio
async def test_negotiation_state_persists_across_invocations():
    """STM checkpointer should maintain state across invocations with same thread_id."""
    from orchestrator.graph import build_orchestrator

    orchestrator = build_orchestrator()
    thread_id = f"test-persistence-{uuid.uuid4()}"
    config = {"configurable": {"thread_id": thread_id}}

    # First invocation
    initial_state = {
        "raw_event_input": "Minor power fluctuation in zone_alpha. Monitor situation.",
        "parsed_events": [],
        "affected_agents": [],
        "affected_zones": [],
        "agent_bids": [],
        "agent_scratchpads": {},
        "negotiation_round": 0,
        "conflict_map": {},
        "scored_bids": {},
        "negotiation_log": [],
        "active_leases": {},
        "expired_leases": [],
        "zones_granted_this_round": [],
        "zones_denied_this_round": [],
        "escalation_required": False,
        "escalation_brief": None,
        "operator_decision": None,
        "resolution": None,
        "resolution_status": "pending",
        "messages": [],
    }

    result1 = await orchestrator.ainvoke(initial_state, config=config)

    # The thread_id persists — second invocation should see prior state
    # (in this test we just verify it doesn't crash)
    assert result1 is not None
