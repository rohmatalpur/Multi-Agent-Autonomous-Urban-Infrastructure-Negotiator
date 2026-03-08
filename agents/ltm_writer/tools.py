"""
LTM writer agent tools.

Wraps the existing LTM writer node logic as @tool functions for use in
the create_react_agent LTM writer agent.

Tool call order (deterministic — enforced by prompt):
  1. summarize_outcome         — LLM writes embeddable summary + outcome record
  2. update_zone_ledger        — update deprivation ledgers for all zones
  3. update_agent_reputation   — upsert win/loss stats
  4. write_to_vector_store     — embed + store NegotiationOutcome
  5. write_postmortem          — (conditional) only for escalated/failed runs
"""
import json
import uuid
from datetime import datetime, timezone
from typing import Any

from langchain_core.tools import tool

from config.logging_config import get_logger
from config.settings import settings

logger = get_logger(__name__)

# Module-level context: loaded before each LTM writer agent invocation
_LTM_CONTEXT: dict[str, Any] = {}


def load_ltm_context(
    resolution: dict | None,
    agent_bids: list,
    parsed_events: list,
    scored_bids: dict,
    zones_granted: list,
    zones_denied: list,
    resolution_status: str,
    escalation_required: bool,
    escalation_brief: str | None,
    operator_decision: str | None,
    negotiation_log: list,
    equity_flags: list,
    active_leases: dict,
) -> None:
    """Populate the context store before invoking the LTM writer agent."""
    _LTM_CONTEXT.update({
        "resolution": resolution,
        "agent_bids": agent_bids,
        "parsed_events": parsed_events,
        "scored_bids": scored_bids,
        "zones_granted": zones_granted,
        "zones_denied": zones_denied,
        "resolution_status": resolution_status,
        "escalation_required": escalation_required,
        "escalation_brief": escalation_brief,
        "operator_decision": operator_decision,
        "negotiation_log": negotiation_log,
        "equity_flags": equity_flags,
        "active_leases": active_leases,
        "outcome_record": None,
    })


@tool
def summarize_outcome() -> dict:
    """
    Generate an LLM summary of the negotiation outcome for vector embedding.
    This summary captures the essence for future semantic retrieval.

    Must be called FIRST before any other LTM write operations.

    Returns:
        Dict with outcome_record and outcome_summary text.
    """
    from langchain_core.messages import HumanMessage, SystemMessage
    from langchain_openai import ChatOpenAI
    from agents.ltm_writer.outcome_summarizer import (
        SUMMARIZER_SYSTEM,
        SUMMARIZER_HUMAN,
        _determine_fairness,
    )

    ctx = _LTM_CONTEXT
    bids = ctx.get("agent_bids", [])
    events = ctx.get("parsed_events", [])
    resolution = ctx.get("resolution") or {}

    bids_summary = [
        {
            "agent_id": b.get("agent_id"),
            "zone_id": b.get("city_zone_id"),
            "urgency": b.get("urgency_level"),
            "deprivation_score": b.get("deprivation_score"),
            "vulnerability_index": b.get("zone_vulnerability_index"),
        }
        for b in bids
    ]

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
                resolution_status=ctx.get("resolution_status", "unknown"),
                zones_granted=ctx.get("zones_granted", []),
                zones_denied=ctx.get("zones_denied", []),
                was_escalated=ctx.get("escalation_required", False),
                events_summary=events_summary,
                resolution=json.dumps(resolution, indent=2),
                bids_summary=json.dumps(bids_summary, indent=2),
            )),
        ])
        summary_text = str(response.content)
    except Exception as exc:
        logger.error("Outcome summarizer failed", error=str(exc))
        summary_text = (
            f"Negotiation outcome: status={ctx.get('resolution_status')}. "
            f"Zones granted: {ctx.get('zones_granted')}. "
            f"Zones denied: {ctx.get('zones_denied')}."
        )

    incident_id = bids[0].get("incident_id", str(uuid.uuid4())) if bids else str(uuid.uuid4())
    deprivation_at_resolution = {b["agent_id"]: b.get("deprivation_score", 0.0) for b in bids}

    # Determine fairness outcome
    granted_set = set(ctx.get("zones_granted", []))
    if ctx.get("escalation_required"):
        fairness = "escalated"
    elif any(b.get("city_zone_id") not in granted_set and b.get("deprivation_score", 0) > 0.5 for b in bids):
        fairness = "performance_prioritized"
    else:
        fairness = "equitable"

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
            if b.get("city_zone_id") in ctx.get("zones_denied", [])
        ],
        "rounds_taken": len(ctx.get("negotiation_log", [])),
        "was_escalated": ctx.get("escalation_required", False),
        "operator_overrode": bool(ctx.get("operator_decision")),
        "deprivation_scores_at_resolution": deprivation_at_resolution,
        "fairness_outcome": fairness,
        "outcome_summary": summary_text,
    }

    _LTM_CONTEXT["outcome_record"] = outcome_record
    logger.info("Outcome summary generated", outcome_id=outcome_record["outcome_id"])

    return {
        "outcome_id": outcome_record["outcome_id"],
        "fairness_outcome": fairness,
        "summary_preview": summary_text[:200],
        "success": True,
    }


@tool
def update_zone_ledger() -> dict:
    """
    Update ZoneResourceHistory for all zones with grant/denial results.
    Recomputes deprivation scores so next negotiation has accurate fairness data.

    Call this AFTER summarize_outcome.

    Returns:
        Dict with list of updated zones.
    """
    from memory.ltm_store import LTMStore

    ctx = _LTM_CONTEXT
    ltm = LTMStore()

    zones_granted = set(ctx.get("zones_granted", []))
    zones_denied = set(ctx.get("zones_denied", []))
    bids = ctx.get("agent_bids", [])

    updated = []
    for bid in bids:
        zone_id = bid.get("city_zone_id", "")
        if not zone_id:
            continue
        was_granted = zone_id in zones_granted
        resource_id = (bid.get("resources_requested") or ["unknown"])[0]
        try:
            ltm.update_zone_history_after_resolution(zone_id, was_granted, resource_id)
            updated.append({"zone_id": zone_id, "was_granted": was_granted})
            logger.info("Zone ledger updated", zone_id=zone_id, was_granted=was_granted)
        except Exception as exc:
            logger.error("Zone ledger update failed", zone_id=zone_id, error=str(exc))

    return {"updated_zones": updated, "success": True}


@tool
def update_agent_reputation() -> dict:
    """
    Update per-agent win/loss reputation statistics in the database.

    Call this AFTER update_zone_ledger.

    Returns:
        Dict with updated agents list.
    """
    ctx = _LTM_CONTEXT
    scored = ctx.get("scored_bids", {})
    bids = ctx.get("agent_bids", [])
    zones_granted = set(ctx.get("zones_granted", []))

    try:
        import psycopg2
        from config.settings import settings as cfg
        conn = psycopg2.connect(cfg.postgres_url)
        conn.autocommit = False
        updated = []

        for bid in bids:
            agent_id = bid.get("agent_id", "")
            zone_id = bid.get("city_zone_id", "")
            was_granted = zone_id in zones_granted
            score_info = scored.get(agent_id, {})

            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO agent_reputation (
                        agent_id, total_bids, bids_granted, bids_denied,
                        avg_composite_score, last_updated
                    ) VALUES (%s, 1, %s, %s, %s, %s)
                    ON CONFLICT (agent_id) DO UPDATE SET
                        total_bids = agent_reputation.total_bids + 1,
                        bids_granted = agent_reputation.bids_granted + %s,
                        bids_denied = agent_reputation.bids_denied + %s,
                        avg_composite_score = (
                            agent_reputation.avg_composite_score * agent_reputation.total_bids
                            + EXCLUDED.avg_composite_score
                        ) / (agent_reputation.total_bids + 1),
                        last_updated = EXCLUDED.last_updated
                    """,
                    (
                        agent_id,
                        1 if was_granted else 0,
                        0 if was_granted else 1,
                        score_info.get("composite_score", 0.0),
                        datetime.now(timezone.utc).isoformat(),
                        1 if was_granted else 0,
                        0 if was_granted else 1,
                    ),
                )
            conn.commit()
            updated.append(agent_id)

        conn.close()
        logger.info("Agent reputation updated", agents=updated)
        return {"updated_agents": updated, "success": True}

    except Exception as exc:
        logger.warning("Reputation update failed (non-fatal)", error=str(exc))
        return {"updated_agents": [], "success": False, "error": str(exc)}


@tool
def write_to_vector_store() -> dict:
    """
    Embed the outcome summary and store it in the pgvector NegotiationOutcome table.
    Enables future negotiations to retrieve this as a semantic precedent.

    Call this AFTER update_agent_reputation.

    Returns:
        Dict confirming the stored outcome_id.
    """
    from memory.ltm_store import LTMStore

    ctx = _LTM_CONTEXT
    outcome_record = ctx.get("outcome_record")

    if not outcome_record:
        return {"success": False, "error": "outcome_record not available — call summarize_outcome first"}

    try:
        ltm = LTMStore()
        ltm.store_outcome(outcome_record)
        logger.info("Outcome stored in vector store", outcome_id=outcome_record["outcome_id"])
        return {"outcome_id": outcome_record["outcome_id"], "success": True}
    except Exception as exc:
        logger.error("Vector store write failed", error=str(exc))
        return {"success": False, "error": str(exc)}


@tool
def write_postmortem(failure_mode: str, root_cause: str, recommendations: list[str]) -> dict:
    """
    Generate and store an incident postmortem for failed, escalated, or
    equity-flagged negotiations. Only call this when resolution_status is
    'escalated' or 'failed', or equity_flags is not empty.

    Args:
        failure_mode: Brief classification of what went wrong.
        root_cause: Analysis of why automated resolution failed.
        recommendations: List of suggested improvements.

    Returns:
        Dict confirming postmortem storage.
    """
    from memory.ltm_store import LTMStore

    ctx = _LTM_CONTEXT
    outcome_record = ctx.get("outcome_record") or {}
    bids = ctx.get("agent_bids", [])
    events = ctx.get("parsed_events", [])

    postmortem = {
        "postmortem_id": str(uuid.uuid4()),
        "incident_id": outcome_record.get("incident_id", str(uuid.uuid4())),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "failure_mode": failure_mode,
        "root_cause_analysis": root_cause,
        "recommendations": recommendations,
        "agents_involved": [b.get("agent_id") for b in bids],
        "zones_involved": list(set(z for e in events for z in e.get("affected_zones", []))),
    }

    try:
        ltm = LTMStore()
        ltm.store_postmortem(postmortem)
        logger.info("Postmortem stored", postmortem_id=postmortem["postmortem_id"])
        return {"postmortem_id": postmortem["postmortem_id"], "success": True}
    except Exception as exc:
        logger.error("Postmortem storage failed", error=str(exc))
        return {"success": False, "error": str(exc)}
