"""
conflict_detector_node — Identifies which domain agents need to respond
to the parsed events and which city zones are affected.

Output: affected_agents (list[str]), affected_zones (list[str])

Logic:
  - Each event type maps to relevant agent IDs
  - Critical/high severity events activate all agents
  - Deduplicates across multiple events
"""
from config.logging_config import get_logger
from config.zone_agent_map import AGENT_EVENT_TYPES, AGENT_ZONE_MAP, DOMAIN_AGENTS
from state.models import CityEvent
from state.orchestrator_state import OrchestratorState

logger = get_logger(__name__)


def conflict_detector_node(state: OrchestratorState) -> dict:
    """
    Determine which agents need to respond and which zones are affected.

    Returns affected_agents and affected_zones lists (deduplicated).
    """
    parsed_events: list[CityEvent] = state.get("parsed_events", [])

    if not parsed_events:
        logger.warning("No parsed events found in conflict_detector")
        return {"affected_agents": [], "affected_zones": []}

    affected_agents: set[str] = set()
    affected_zones: set[str] = set()

    for event in parsed_events:
        event_type = event.get("event_type", "")
        severity = event.get("severity", "medium")
        event_zones = event.get("affected_zones", [])

        affected_zones.update(event_zones)

        # out_of_domain events activate no agents
        if event_type == "out_of_domain":
            pass

        # maintenance events: activate only the agent governing the mentioned zone
        elif event_type == "maintenance":
            for agent_id, zone_id in AGENT_ZONE_MAP.items():
                if zone_id in event_zones:
                    affected_agents.add(agent_id)
            # Fallback: if no zone matched, activate all maintenance-capable agents
            if not affected_agents:
                for agent_id, etypes in AGENT_EVENT_TYPES.items():
                    if "maintenance" in etypes:
                        affected_agents.add(agent_id)

        # Critical/high events activate all agents
        elif severity in ("critical", "high"):
            affected_agents.update(DOMAIN_AGENTS)

        else:
            # Only activate agents whose event types match
            for agent_id, event_types in AGENT_EVENT_TYPES.items():
                if event_type in event_types:
                    affected_agents.add(agent_id)

            # Emergency is always activated when accidents or outages occur
            if event_type in ("accident", "outage"):
                affected_agents.add("emergency")

    agents_list = sorted(affected_agents)
    zones_list = sorted(affected_zones)

    logger.info(
        "Conflict detection complete",
        affected_agents=agents_list,
        affected_zones=zones_list,
        num_events=len(parsed_events),
    )

    return {
        "affected_agents": agents_list,
        "affected_zones": zones_list,
    }
