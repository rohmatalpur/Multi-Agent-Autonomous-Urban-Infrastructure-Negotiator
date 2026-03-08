"""
Orchestrator Graph — Top-level AUIN StateGraph.

This is the main graph that coordinates all agents. It uses:
  - MemorySaver checkpointer for STM (state persists across thread invocations)
  - Send() for parallel domain agent fan-out
  - interrupt() inside human_escalation_node for operator input
  - create_react_agent-based domain agents (Phase 2)
  - create_react_agent-based negotiation agent (Phase 3)
  - create_react_agent-based LTM writer agent (Phase 4)

Execution flow:
  START
    ↓ event_ingestion_node        — parse raw alert text
    ↓ conflict_detector_node      — identify affected agents + zones
    ↓ lease_registry_loader_node  — sync active_leases → registry, evict expired
    ↓ [Send() fan-out] ──────────────────────────────────────────────────┐
    │  run_power_grid  run_traffic  run_emergency  run_events_mgmt  run_weather
    │  (all parallel — bids accumulated via operator.add)               │
    └─────────────────────────────────────────────────────────────────→ negotiation_agent_node
    ↓ (conditional)
    │  [escalation_required=True] → human_escalation_node (interrupt)
    │                                   ↓
    │                               apply_operator_decision_node
    │                                   ↓
    │  [resolved]                → resolution_writer_node
    ↓
    ltm_writer_agent_node
    ↓
    END
"""
from functools import lru_cache

from langgraph.graph import END, START, StateGraph

from agents.domain.domain_agent import run_domain_agent
from agents.ltm_writer.ltm_writer_agent import run_ltm_writer_agent
from agents.negotiation.negotiation_agent import run_negotiation_agent
from config.logging_config import get_logger
from memory.checkpointers import get_memory_checkpointer
from orchestrator.nodes.conflict_detector import conflict_detector_node
from orchestrator.nodes.event_ingestion import event_ingestion_node
from orchestrator.nodes.human_escalation import (
    apply_operator_decision_node,
    human_escalation_node,
)
from orchestrator.nodes.lease_loader import lease_registry_loader_node
from orchestrator.nodes.out_of_domain import out_of_domain_node
from orchestrator.nodes.resolution_writer import resolution_writer_node
from orchestrator.routing import fan_out_to_agents, route_after_ingestion, route_after_negotiation
from state.orchestrator_state import OrchestratorState

logger = get_logger(__name__)


# ── Domain agent runner wrappers ──────────────────────────────────────
# Each wrapper calls the create_react_agent-based domain agent and returns
# the bid in the format expected by OrchestratorState (agent_bids list).

def _make_agent_runner(agent_id: str):
    """Factory for domain agent runner nodes using the new create_react_agent."""

    def runner(state: dict) -> dict:
        current_events = state.get("current_events", [])
        active_leases = state.get("active_leases", {})
        thread_id = state.get("parent_thread_id") or "default"

        bid = run_domain_agent(
            agent_id=agent_id,
            current_events=current_events,
            active_leases=active_leases,
            thread_id=thread_id,
        )
        return {"agent_bids": [bid] if bid else []}

    runner.__name__ = f"run_{agent_id}"
    return runner


run_power_grid  = _make_agent_runner("power_grid")
run_traffic     = _make_agent_runner("traffic")
run_emergency   = _make_agent_runner("emergency")
run_events_mgmt = _make_agent_runner("events_mgmt")
run_weather     = _make_agent_runner("weather")


# ── Negotiation agent node ────────────────────────────────────────────

def negotiation_agent_node(state: OrchestratorState) -> dict:
    """
    Run the create_react_agent-based negotiation mediator.
    Returns updates to OrchestratorState fields.
    """
    thread_id = state.get("parent_thread_id") or state.get("current_run_id") or "default"

    outcome = run_negotiation_agent(
        agent_bids=state.get("agent_bids", []),
        active_leases=state.get("active_leases") or {},
        negotiation_round=state.get("negotiation_round", 1),
        thread_id=thread_id,
        declined_bids=state.get("declined_bids") or {},
    )

    return {
        "resolution": outcome.get("resolution"),
        "active_leases": outcome.get("active_leases", {}),
        "zones_granted_this_round": outcome.get("zones_granted_this_round", []),
        "zones_denied_this_round": outcome.get("zones_denied_this_round", []),
        "resolution_status": outcome.get("resolution_status", "failed"),
        "escalation_required": outcome.get("escalation_required", False),
        "escalation_brief": outcome.get("escalation_brief"),
        "conflict_map": outcome.get("conflict_map", {}),
        "scored_bids": outcome.get("scored_bids", {}),
        "declined_bids": outcome.get("declined_bids", {}),
        "equity_flags": outcome.get("equity_flags", []),
        "negotiation_log": outcome.get("negotiation_log", []),
    }


# ── LTM writer agent node ─────────────────────────────────────────────

def ltm_writer_agent_node(state: OrchestratorState) -> dict:
    """
    Run the create_react_agent-based LTM writer to persist outcomes.
    Returns empty dict — LTM writes are side effects only.
    """
    thread_id = state.get("parent_thread_id") or state.get("current_run_id") or "default"

    run_ltm_writer_agent(
        resolution=state.get("resolution"),
        agent_bids=state.get("agent_bids", []),
        parsed_events=state.get("parsed_events", []),
        scored_bids=state.get("scored_bids", {}),
        zones_granted=state.get("zones_granted_this_round", []),
        zones_denied=state.get("zones_denied_this_round", []),
        resolution_status=state.get("resolution_status", "unknown"),
        escalation_required=state.get("escalation_required", False),
        escalation_brief=state.get("escalation_brief"),
        operator_decision=state.get("operator_decision"),
        negotiation_log=list(state.get("negotiation_log", [])),
        equity_flags=list((state.get("resolution") or {}).get("equity_flags", [])),
        active_leases=state.get("active_leases") or {},
        thread_id=thread_id,
    )

    return {}   # LTM writes are side effects; state unchanged


@lru_cache(maxsize=1)
def build_orchestrator():
    """
    Build and compile the top-level AUIN orchestrator graph.

    Returns a compiled StateGraph with MemorySaver checkpointer.
    Thread-safe: each negotiation uses a unique thread_id.
    """
    builder = StateGraph(OrchestratorState)

    # ── Orchestrator Nodes ─────────────────────────────────────────
    builder.add_node("event_ingestion", event_ingestion_node)
    builder.add_node("out_of_domain_handler", out_of_domain_node)
    builder.add_node("conflict_detector", conflict_detector_node)
    builder.add_node("lease_registry_loader", lease_registry_loader_node)

    # Domain agent runner nodes (fan-out targets — now backed by create_react_agent)
    builder.add_node("run_power_grid",  run_power_grid)
    builder.add_node("run_traffic",     run_traffic)
    builder.add_node("run_emergency",   run_emergency)
    builder.add_node("run_events_mgmt", run_events_mgmt)
    builder.add_node("run_weather",     run_weather)

    # Agent nodes replacing compiled subgraphs
    builder.add_node("negotiation_agent", negotiation_agent_node)
    builder.add_node("ltm_writer_agent",  ltm_writer_agent_node)

    # Human escalation nodes
    builder.add_node("human_escalation",       human_escalation_node)
    builder.add_node("apply_operator_decision", apply_operator_decision_node)

    # Resolution writer
    builder.add_node("resolution_writer", resolution_writer_node)

    # ── Edges ──────────────────────────────────────────────────────
    builder.add_edge(START, "event_ingestion")
    builder.add_conditional_edges(
        "event_ingestion",
        route_after_ingestion,
        {
            "out_of_domain_handler": "out_of_domain_handler",
            "conflict_detector": "conflict_detector",
        },
    )
    builder.add_edge("out_of_domain_handler", END)

    # Lease loader runs AFTER conflict detection and BEFORE fan-out
    builder.add_edge("conflict_detector", "lease_registry_loader")

    # Parallel fan-out via Send() from lease_registry_loader
    builder.add_conditional_edges(
        "lease_registry_loader",
        fan_out_to_agents,
        [
            "run_power_grid",
            "run_traffic",
            "run_emergency",
            "run_events_mgmt",
            "run_weather",
        ],
    )

    # All runner outputs feed into negotiation agent
    for runner_node in ["run_power_grid", "run_traffic", "run_emergency",
                        "run_events_mgmt", "run_weather"]:
        builder.add_edge(runner_node, "negotiation_agent")

    # After negotiation: escalate or write resolution
    builder.add_conditional_edges(
        "negotiation_agent",
        route_after_negotiation,
        {
            "human_escalation": "human_escalation",
            "resolution_writer": "resolution_writer",
        },
    )

    # Human escalation path
    builder.add_edge("human_escalation", "apply_operator_decision")
    builder.add_edge("apply_operator_decision", "resolution_writer")

    # Resolution → LTM writer agent → END
    builder.add_edge("resolution_writer", "ltm_writer_agent")
    builder.add_edge("ltm_writer_agent", END)

    # Compile with STM checkpointer
    checkpointer = get_memory_checkpointer()
    return builder.compile(checkpointer=checkpointer)
