"""
Domain agent factory using create_react_agent.

Each of the 5 domain agents (power_grid, traffic, emergency, events_mgmt, weather)
is built by this factory. The resulting compiled agent replaces the old
build_domain_subgraph() StateGraph subgraphs.

Architecture:
  - create_react_agent wraps the LLM with the agent's full tool set
  - The LLM calls tools in an enforced order via the system prompt
  - Each agent has an isolated MemorySaver checkpointer (namespaced thread_id)
  - The orchestrator's runner node calls the agent, extracts the bid from
    the last submit_bid tool result, and returns it to OrchestratorState

Tool call order (enforced by prompt):
  1. retrieve_zone_memory        — LTM context
  2. <sensor tools>              — live readings (any order, multiple calls OK)
  3. check_rbac_permissions      — validate permissions
  4. check_active_leases         — identify occupied resources
  5. submit_bid                  — finalise and submit bid
"""
import json
from functools import lru_cache

from langchain_core.messages import AIMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent

from agents.domain.tools import build_domain_agent_tools
from config.logging_config import get_logger
from config.settings import settings
from config.zone_agent_map import AGENT_RESOURCE_IDS, AGENT_ZONE_MAP
from memory.checkpointers import get_agent_checkpointer

logger = get_logger(__name__)

SYSTEM_PROMPT_TEMPLATE = """You are the {agent_id} domain agent for the AUIN (Adaptive Urban Infrastructure Negotiator) system.
Your city zone is {zone_id}.

{domain_context}

MANDATORY TOOL SEQUENCE — you MUST follow every step, no exceptions:

STEP 1 — Call retrieve_zone_memory to load your zone's LTM context.
STEP 2 — Call 1-2 sensor tools relevant to the current events to gather live data.
STEP 3 — Call check_rbac_permissions with the incident_severity you've assessed
         (use 'low', 'medium', 'high', or 'critical').
         If status='FAIL' is returned, skip step 4-5 and stop.
STEP 4 — Call check_active_leases to see which of your resources are currently occupied.
         Do NOT request anything listed under 'occupied_by_other'.
STEP 5 — If the event genuinely affects your domain and you need resources, call submit_bid.
         If after reviewing sensor data and LTM context you conclude the event has no meaningful
         impact on your zone and you require no resources, you may skip submit_bid and explain why.

FAIRNESS NOTE: Set priority_score honestly — 0.0=routine, 0.5=elevated, 1.0=life-threatening.
Do NOT inflate it. The mediator already accounts for your zone's deprivation history.

AVAILABLE RESOURCE IDs for this agent: {available_resource_ids}
"""

# Per-agent domain context injected into the system prompt
_AGENT_DOMAIN_CONTEXT: dict[str, str] = {
    "power_grid": (
        "Your domain: power distribution for {zone_id}. You manage substations, backup feeds, "
        "and grid stability. Assess power-related events and bid only if your zone's supply needs stabilising."
    ),
    "traffic": (
        "Your domain: traffic signals, intersections, and road management for {zone_id}. "
        "Power outages can affect traffic signals. Assess whether your signals are impacted before deciding to bid."
    ),
    "emergency": (
        "Your domain: emergency response (ambulances, medical teams, first responders) for {zone_id}. "
        "Respond to accidents, casualties, and medical emergencies. Bid only if your resources are needed."
    ),
    "events_mgmt": (
        "Your domain: crowd management, event venues, and public gatherings for {zone_id}. "
        "Bid only if there is an active event or gathering that is genuinely affected by the incident."
    ),
    "weather": (
        "Your domain: drainage pumps, flood barriers, and weather resilience for {zone_id}. "
        "Respond to weather events and flooding risks. Bid only if your infrastructure is at real risk."
    ),
}


def _extract_bid_from_messages(messages: list) -> dict | None:
    """
    Extract the bid dict from the last submit_bid tool result in messages.
    Returns None if submit_bid was never called.
    """
    # Walk messages in reverse to find the last submit_bid ToolMessage
    for msg in reversed(messages):
        if isinstance(msg, ToolMessage):
            # ToolMessage.name is the tool that was called
            tool_name = getattr(msg, "name", "") or ""
            if "submit_bid" in tool_name:
                try:
                    content = msg.content
                    if isinstance(content, str):
                        result = json.loads(content)
                    else:
                        result = content
                    if isinstance(result, dict) and result.get("bid_accepted"):
                        return result.get("bid")
                except (json.JSONDecodeError, AttributeError):
                    pass
    return None


def _extract_situation_summary(messages: list) -> str:
    """Extract situation_summary from submit_bid result or last AI message."""
    for msg in reversed(messages):
        if isinstance(msg, ToolMessage):
            tool_name = getattr(msg, "name", "") or ""
            if "submit_bid" in tool_name:
                try:
                    content = msg.content
                    if isinstance(content, str):
                        result = json.loads(content)
                    else:
                        result = content
                    if isinstance(result, dict):
                        return result.get("situation_summary", "")
                except (json.JSONDecodeError, AttributeError):
                    pass
    # Fallback: last AI message content
    for msg in reversed(messages):
        if isinstance(msg, AIMessage):
            return str(msg.content)[:500]
    return ""


@lru_cache(maxsize=5)
def build_domain_agent(agent_id: str):  # noqa: max-complexity
    """
    Build and cache a compiled create_react_agent for the given domain agent.

    Returns a compiled LangGraph graph ready for .invoke() or .ainvoke().
    Cached so each agent is compiled once per process.
    """
    zone_id = AGENT_ZONE_MAP.get(agent_id, f"zone_{agent_id}")
    available_ids = AGENT_RESOURCE_IDS.get(agent_id, [])

    domain_context = _AGENT_DOMAIN_CONTEXT.get(agent_id, "").format(zone_id=zone_id)

    system_prompt = SYSTEM_PROMPT_TEMPLATE.format(
        agent_id=agent_id,
        zone_id=zone_id,
        domain_context=domain_context,
        available_resource_ids=", ".join(available_ids),
    )

    llm = ChatOpenAI(
        model=settings.llm_model,
        temperature=settings.llm_temperature,
        openai_api_key=settings.openai_api_key,
    )

    tools = build_domain_agent_tools(agent_id, zone_id)
    checkpointer = get_agent_checkpointer(agent_id)

    agent = create_react_agent(
        model=llm,
        tools=tools,
        prompt=system_prompt,
        checkpointer=checkpointer,
    )

    logger.info(
        "Domain agent built",
        agent_id=agent_id,
        zone_id=zone_id,
        tool_count=len(tools),
    )
    return agent


def clear_agent_cache() -> None:
    """Clear the lru_cache so agents are rebuilt with updated prompts/tools."""
    build_domain_agent.cache_clear()


def run_domain_agent(
    agent_id: str,
    current_events: list[dict],
    active_leases: dict,
    thread_id: str,
) -> dict | None:
    """
    Run the domain agent for a single negotiation turn.

    Args:
        agent_id: Domain agent identifier.
        current_events: List of CityEvent dicts for this agent.
        active_leases: Current active_leases from OrchestratorState.
        thread_id: Namespaced thread ID for this agent's checkpointer.

    Returns:
        AgentBid dict or None if the agent failed to produce a bid.
    """
    from memory.checkpointers import make_agent_config
    from memory.lease_registry import load_registry
    from state.models import ResourceLease

    # Sync leases into registry so tools see current state
    load_registry(active_leases)

    agent = build_domain_agent(agent_id)
    config = make_agent_config(thread_id, agent_id)

    input_state = {
        "messages": [
            {
                "role": "user",
                "content": (
                    f"Analyze these city events and submit your resource bid:\n"
                    f"{json.dumps(current_events, indent=2)}"
                ),
            }
        ]
    }

    logger.info("Domain agent starting", agent_id=agent_id, events_count=len(current_events))

    try:
        result = agent.invoke(input_state, config=config)
        messages = result.get("messages", [])
        bid = _extract_bid_from_messages(messages)

        if bid:
            logger.info(
                "Domain agent bid extracted",
                agent_id=agent_id,
                resources=bid.get("resources_requested", []),
                urgency=bid.get("urgency_level"),
            )
        else:
            logger.warning("Domain agent produced no bid", agent_id=agent_id)

        return bid

    except Exception as exc:
        logger.error("Domain agent failed", agent_id=agent_id, error=str(exc))
        return None
