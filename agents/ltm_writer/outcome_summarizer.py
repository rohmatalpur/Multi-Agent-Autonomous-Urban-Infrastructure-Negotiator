"""
outcome_summarizer_node — LLM generates an embeddable outcome summary.

The summary is optimized for semantic retrieval — it captures the "essence"
of what happened so future negotiations can find similar past incidents.
The summary text is what gets embedded into pgvector.
"""
import json
import uuid
from datetime import datetime, timezone

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from config.logging_config import get_logger
from config.settings import settings
from state.negotiation_state import LTMWriterState

logger = get_logger(__name__)

SUMMARIZER_SYSTEM = """You are writing a concise, semantically rich summary of a city infrastructure
negotiation outcome. This summary will be embedded into a vector database for future semantic retrieval.

Write it so that future incidents with similar characteristics (same event types, similar zone profiles,
similar fairness context) will retrieve this record via similarity search.

Include in your summary:
- Event types and severity
- Which zones and agents were involved
- What resources were contested
- How it was resolved (who won, by what margin)
- The fairness outcome (equitable/performance-prioritized/escalated)
- Key factors that drove the decision (deprivation, vulnerability, urgency)

Keep it under 200 words. Write it as a single paragraph."""

SUMMARIZER_HUMAN = """NEGOTIATION RESULTS:
Resolution Status: {resolution_status}
Zones Granted: {zones_granted}
Zones Denied: {zones_denied}
Was Escalated: {was_escalated}

EVENTS:
{events_summary}

RESOLUTION DETAILS:
{resolution}

AGENT BIDS SUMMARY (deprivation + vulnerability):
{bids_summary}

Write the embeddable outcome summary now."""


def outcome_summarizer_node(state: LTMWriterState) -> dict:
    """Generate an LLM summary of the negotiation outcome for vector embedding."""
    logger.info("Generating outcome summary")

    bids = state.get("agent_bids", [])
    bids_summary = [
        {
            "agent_id": b.get("agent_id"),
            "zone_id": b.get("city_zone_id"),
            "urgency": b.get("urgency_level"),
            "deprivation_score": b.get("deprivation_score"),
            "vulnerability_index": b.get("vulnerability_index"),
        }
        for b in bids
    ]

    events = state.get("parsed_events", [])
    events_summary = json.dumps(
        [{"type": e.get("event_type"), "severity": e.get("severity"), "zones": e.get("affected_zones")}
         for e in events],
        indent=2,
    )

    try:
        llm = ChatOpenAI(
            model=settings.llm_model,
            temperature=0.0,
            openai_api_key=settings.openai_api_key,
        )
        response = llm.invoke([
            SystemMessage(content=SUMMARIZER_SYSTEM),
            HumanMessage(content=SUMMARIZER_HUMAN.format(
                resolution_status=state.get("resolution_status", "unknown"),
                zones_granted=state.get("zones_granted_this_round", []),
                zones_denied=state.get("zones_denied_this_round", []),
                was_escalated=state.get("escalation_required", False),
                events_summary=events_summary,
                resolution=json.dumps(state.get("resolution") or {}, indent=2),
                bids_summary=json.dumps(bids_summary, indent=2),
            )),
        ])
        summary_text = response.content
    except Exception as e:
        logger.error("Outcome summarizer LLM failed", error=str(e))
        summary_text = (
            f"Negotiation outcome: status={state.get('resolution_status')}. "
            f"Zones granted: {state.get('zones_granted_this_round')}. "
            f"Zones denied: {state.get('zones_denied_this_round')}. "
            f"Escalated: {state.get('escalation_required')}."
        )

    # Build the full NegotiationOutcome record
    resolution = state.get("resolution") or {}
    incident_id = bids[0].get("incident_id", str(uuid.uuid4())) if bids else str(uuid.uuid4())

    deprivation_at_resolution = {
        b["agent_id"]: b.get("deprivation_score", 0.0) for b in bids
    }

    fairness_outcome = _determine_fairness(state)

    outcome_record = {
        "outcome_id": str(uuid.uuid4()),
        "incident_id": incident_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "events_summary": events_summary,
        "zones_involved": list(set(z for e in events for z in e.get("affected_zones", []))),
        "agents_involved": [b.get("agent_id") for b in bids],
        "resources_contested": list(resolution.get("allocations", {}).keys()),
        "winner_by_resource": resolution.get("allocations", {}),
        "denied_agents": [
            b.get("agent_id") for b in bids
            if b.get("city_zone_id") in (state.get("zones_denied_this_round") or [])
        ],
        "rounds_taken": state.get("negotiation_round", 1) if hasattr(state, "get") else 1,
        "was_escalated": state.get("escalation_required", False),
        "operator_overrode": bool(state.get("operator_decision")),
        "deprivation_scores_at_resolution": deprivation_at_resolution,
        "fairness_outcome": fairness_outcome,
        "outcome_summary": summary_text,
    }

    logger.info("Outcome summary generated", outcome_id=outcome_record["outcome_id"])
    return {"resolution": {**(state.get("resolution") or {}), "outcome_record": outcome_record}}


def _determine_fairness(state: LTMWriterState) -> str:
    """Classify the fairness outcome of the negotiation."""
    if state.get("escalation_required"):
        return "escalated"
    bids = state.get("agent_bids", [])
    if not bids:
        return "equitable"
    granted = set(state.get("zones_granted_this_round", []))
    # If any high-deprivation zone was denied, it's performance-prioritized
    for bid in bids:
        if bid.get("city_zone_id") not in granted and bid.get("deprivation_score", 0.0) > 0.5:
            return "performance_prioritized"
    return "equitable"
