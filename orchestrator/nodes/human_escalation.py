"""
human_escalation_node — Interrupt node for operator input.

Uses langgraph.types.interrupt() to pause execution and present the
operator with a structured escalation brief. Execution resumes when
the operator provides their decision via graph.invoke() with a Command resume.

apply_operator_decision_node — Applies the operator's decision to the resolution.
Also logs the decision to LangSmith as labeled feedback and stores it in LTM
as a HumanOverrideDecision for future few-shot use by the mediator.
"""
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from config.logging_config import get_logger
from config.settings import settings
from langgraph.types import interrupt
from state.orchestrator_state import OrchestratorState

logger = get_logger(__name__)


def human_escalation_node(state: OrchestratorState) -> dict:
    """
    Interrupt execution and wait for operator decision.

    The interrupt payload is presented to the operator via the API or UI.
    Execution resumes when graph.invoke() is called with:
        Command(resume={"operator_decision": "..."})

    The operator_decision string should contain the human's resource
    allocation instructions (e.g., "Allocate backup_feeds to emergency agent.
    Deny events_mgmt request due to life-safety priority.").
    """
    escalation_brief = state.get("escalation_brief", "No brief available.")
    scored_bids = state.get("scored_bids", {})
    conflict_map = state.get("conflict_map", {})

    logger.warning(
        "HUMAN ESCALATION — interrupting for operator decision",
        deadlocked_resources=list(conflict_map.keys()),
    )

    # interrupt() suspends the graph and returns the payload to the caller
    # Execution resumes when Command(resume=...) is provided
    operator_input: str = interrupt({
        "type": "human_decision_required",
        "escalation_brief": escalation_brief,
        "deadlocked_resources": conflict_map,
        "scored_bids": scored_bids,
        "instructions": (
            "Review the escalation brief and provide your resource allocation decision. "
            "Specify which agent should receive each contested resource and why."
        ),
    })

    logger.info("Operator decision received", decision_length=len(str(operator_input)))

    return {"operator_decision": str(operator_input)}


def _log_operator_feedback_to_langsmith(
    state: OrchestratorState, operator_decision: str
) -> None:
    """
    Log the operator decision to LangSmith as labeled feedback.

    Captures the run_id from the active LangSmith run tree (when tracing is
    enabled) or falls back to state['current_run_id']. Failures are silenced
    so they never interrupt a negotiation.
    """
    run_id = state.get("current_run_id")
    try:
        from langsmith import get_current_run_tree
        run_tree = get_current_run_tree()
        if run_tree:
            run_id = str(run_tree.id)
    except Exception:
        pass  # langsmith not installed or tracing disabled

    if not run_id:
        logger.debug("No run_id available — skipping LangSmith feedback logging")
        return

    try:
        from langsmith import Client
        Client().create_feedback(
            run_id=run_id,
            key="operator_override",
            score=1.0,
            comment=operator_decision[:500],
        )
        logger.info("Logged operator decision to LangSmith as feedback", run_id=run_id)
    except Exception as e:
        logger.warning("Failed to log operator feedback to LangSmith", error=str(e))


class _ResourceAllocation(BaseModel):
    resource_id: str = Field(description="The exact resource ID being allocated")
    assigned_to: str = Field(description="The agent_id that receives this resource")


class _ParsedDecision(BaseModel):
    allocations: list[_ResourceAllocation] = Field(
        description="One entry per contested resource, each mapped to the agent that should receive it"
    )


def _parse_decision_with_llm(decision_text: str, conflict_map: dict) -> dict[str, str]:
    """
    Use a structured LLM call to parse the operator's free-text decision into
    a resource_id → agent_id mapping.

    Falls back to empty dict if parsing fails — the operator can re-run.
    """
    contested = {r: list(agents) for r, agents in conflict_map.items()}
    prompt = (
        f"The operator made the following allocation decision:\n\"{decision_text}\"\n\n"
        f"Contested resources and their competing agents:\n"
        + "\n".join(f"  {r}: {agents}" for r, agents in contested.items())
        + "\n\nFor each contested resource, identify which agent the operator assigned it to. "
        "Use the exact resource_id and agent_id values from the lists above."
    )
    try:
        llm = ChatOpenAI(
            model=settings.llm_model,
            temperature=0.0,
            openai_api_key=settings.openai_api_key,
        ).with_structured_output(_ParsedDecision)
        parsed: _ParsedDecision = llm.invoke([HumanMessage(content=prompt)])
        return {a.resource_id: a.assigned_to for a in parsed.allocations}
    except Exception as exc:
        logger.error("Failed to parse operator decision with LLM", error=str(exc))
        return {}


def apply_operator_decision_node(state: OrchestratorState) -> dict:
    """
    Parse and apply the operator's decision to finalize resource allocation.

    Logs the decision to LangSmith as labeled feedback (operator_override key)
    and stores it in LTM as a HumanOverrideDecision for future mediator few-shot use.
    """
    operator_decision = state.get("operator_decision", "")
    conflict_map = state.get("conflict_map", {})
    bids = state.get("agent_bids", [])

    logger.info("Applying operator decision", decision=operator_decision[:200])

    # ── LangSmith feedback logging ──────────────────────────────────────
    _log_operator_feedback_to_langsmith(state, operator_decision)

    # ── LTM: store as HumanOverrideDecision for future mediator few-shot ─
    try:
        import uuid
        from datetime import datetime, timezone
        from memory.ltm_store import LTMStore
        incident_id = (
            state.get("parsed_events", [{}])[0].get("event_id", str(uuid.uuid4()))
            if state.get("parsed_events")
            else str(uuid.uuid4())
        )
        deprivation_snapshot = {
            b["city_zone_id"]: b.get("deprivation_score", 0.0)
            for b in bids
        }
        ltm = LTMStore()
        ltm.store_human_override({
            "incident_id": incident_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "escalation_brief": state.get("escalation_brief", ""),
            "operator_decision": operator_decision,
            "operator_rationale": (
                f"Operator resolved deadlock on resources: {list(conflict_map.keys())}. "
                f"Deprivation scores at decision: {deprivation_snapshot}"
            ),
            "resources_reallocated": conflict_map,
            "outcome_fairness_rating": None,
        })
        logger.info("Stored operator decision in LTM as HumanOverrideDecision")
    except Exception as e:
        logger.warning("Failed to store operator decision in LTM", error=str(e))

    agent_to_zone = {b["agent_id"]: b["city_zone_id"] for b in bids}

    # Use LLM structured output to parse operator decision into per-resource allocations
    allocations = _parse_decision_with_llm(operator_decision, conflict_map)

    zones_granted: list[str] = []
    for agent_id in set(allocations.values()):
        zone = agent_to_zone.get(agent_id)
        if zone and zone not in zones_granted:
            zones_granted.append(zone)

    all_zones = {agent_to_zone.get(a, a) for agents in conflict_map.values() for a in agents}
    zones_denied = [z for z in all_zones if z not in zones_granted]

    resolution = dict(state.get("resolution") or {})
    resolution["allocations"] = {**resolution.get("allocations", {}), **allocations}
    resolution["operator_override"] = True
    resolution["operator_decision"] = operator_decision

    return {
        "resolution": resolution,
        "resolution_status": "resolved",
        "zones_granted_this_round": zones_granted,
        "zones_denied_this_round": zones_denied,
    }
