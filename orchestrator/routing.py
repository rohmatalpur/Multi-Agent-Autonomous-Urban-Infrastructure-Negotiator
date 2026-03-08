"""
Orchestrator routing functions.

fan_out_to_agents — Parallel fan-out to domain agent runner nodes via Send().
route_after_negotiation — Route to human_escalation or resolution_writer.
"""
from config.logging_config import get_logger
from config.zone_agent_map import AGENT_ZONE_MAP, filter_events_for_agent
from langgraph.types import Send
from state.orchestrator_state import OrchestratorState

logger = get_logger(__name__)


def fan_out_to_agents(state: OrchestratorState) -> list[Send]:
    """
    Fan out to all affected domain agent runner nodes in parallel.

    Each Send() delivers a DomainAgentState-compatible dict to the
    corresponding runner node (e.g., 'run_power_grid', 'run_traffic').
    Results are accumulated into OrchestratorState.agent_bids via
    the operator.add Annotated reducer.
    """
    affected_agents = state.get("affected_agents", [])
    parsed_events = state.get("parsed_events", [])
    active_leases = state.get("active_leases") or {}

    logger.info("Fan-out to domain agents", agents=affected_agents)

    parent_thread_id = state.get("parent_thread_id") or state.get("current_run_id") or "default"

    sends = []
    for agent_id in affected_agents:
        zone_id = AGENT_ZONE_MAP.get(agent_id, f"{agent_id}_zone")
        agent_events = filter_events_for_agent(parsed_events, agent_id)

        domain_state = {
            "agent_id": agent_id,
            "city_zone_id": zone_id,
            "current_events": agent_events if agent_events else parsed_events,
            "ltm_past_outcomes": [],
            "ltm_zone_profile": {},
            "ltm_zone_history": {},
            "ltm_disaster_calendar": {},
            "ltm_human_overrides": [],
            "situation_summary": "",
            "tool_results": [],
            "agent_reputation": {},
            "rbac_status": "",
            "rbac_permissions": [],
            "draft_bid": None,
            "bid_valid": False,
            "bid_retry_count": 0,
            # Inject current active_leases so domain agents can call check_active_leases
            "active_leases": active_leases,
            # Pass parent_thread_id for namespaced agent checkpointers
            "parent_thread_id": parent_thread_id,
            "messages": [],
        }

        runner_node = f"run_{agent_id}"
        sends.append(Send(runner_node, domain_state))

    return sends


def route_after_ingestion(state: OrchestratorState) -> str:
    """
    Immediately after event_ingestion: short-circuit to out_of_domain_handler
    if every parsed event is out_of_domain; otherwise proceed normally.
    """
    parsed_events = state.get("parsed_events", [])
    if parsed_events and all(e.get("event_type") == "out_of_domain" for e in parsed_events):
        return "out_of_domain_handler"
    return "conflict_detector"


def route_after_negotiation(state: OrchestratorState) -> str:
    """
    After the negotiation subgraph completes:
      escalated → human_escalation_node (interrupt)
      resolved  → resolution_writer_node
      failed    → resolution_writer_node (with failed status)
    """
    if state.get("escalation_required"):
        return "human_escalation"
    return "resolution_writer"
