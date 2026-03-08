"""
Negotiation agent tools.

These tools wrap the existing negotiation node logic and read/write via
the module-level context store (agents/negotiation/context.py).

Tool call order (enforced by mediator system prompt):
  1. detect_conflicts_and_score  — find resource overlaps, score all bids
  2. attempt_consensus           — try to allocate based on scores
  3. (if unresolved) propose_compromise  — LLM compromise proposals
  4. (if deadlocked) escalate_to_human  — set escalation flag
  5. write_final_allocation      — materialise leases in registry
"""
import json
from collections import defaultdict

from langchain_core.tools import tool

from agents.negotiation.context import get_context, update_context
from config.logging_config import get_logger
from config.settings import settings
from memory.deprivation import compute_composite_bid_score
from state.models import is_lease_expired

logger = get_logger(__name__)


@tool
def detect_conflicts_and_score(round_number: int = 1) -> dict:
    """
    Detect resource conflicts across all submitted agent bids, auto-decline
    requests for actively leased resources, then compute composite bid scores.

    Combines conflict detection and bid scoring into a single step since
    scoring is meaningless without first knowing which resources are contested.

    Returns:
        Dict with conflict_map, declined_bids, scored_bids, and a summary.
    """
    from memory.lease_registry import check_resource
    from memory.deprivation import compute_composite_bid_score
    from tools.registry import MEDIATOR_TOOLS_LIST
    from langchain_core.messages import SystemMessage, HumanMessage, ToolMessage
    from langchain_openai import ChatOpenAI

    ctx = get_context()
    bids = ctx["agent_bids"]
    active_leases = ctx["active_leases"]

    # ── Conflict detection ──────────────────────────────────────────────
    resource_claimants: dict[str, list[str]] = defaultdict(list)
    for bid in bids:
        agent_id = bid.get("agent_id", "unknown")
        for resource in bid.get("resources_requested", []):
            resource_claimants[resource].append(agent_id)

    conflict_map: dict[str, list[str]] = {}
    declined_bids: dict[str, str] = {}

    def _active_lease(resource_id):
        reg = check_resource(resource_id)
        if reg:
            return reg
        sl = active_leases.get(resource_id)
        if sl and not is_lease_expired(sl):
            return sl
        return None

    for resource, agents in resource_claimants.items():
        lease = _active_lease(resource)
        if lease:
            holder = lease.get("holder_agent", "")
            expires_at = lease.get("expires_at", "unknown")
            non_holders = [a for a in agents if a != holder]
            if non_holders:
                reason = (
                    f"'{resource}' leased to '{holder}' until {expires_at}. "
                    f"Auto-declined for: {non_holders}"
                )
                declined_bids[resource] = reason
                if holder in agents:
                    conflict_map[resource] = [holder]
                continue

        if len(agents) > 1:
            conflict_map[resource] = agents
        elif agents:
            conflict_map[resource] = agents

    # ── Bid scoring ─────────────────────────────────────────────────────
    scored_bids: dict = {}
    for bid in bids:
        aid = bid["agent_id"]
        vuln = bid.get("zone_vulnerability_index", bid.get("vulnerability_index", 0.0))
        score = compute_composite_bid_score(
            priority_score=bid.get("priority_score", 0.0),
            urgency_level=bid.get("urgency_level", "routine"),
            vulnerability_index=vuln,
            deprivation_score=bid.get("deprivation_score", 0.0),
            precedent_score=0.5,
        )
        scored_bids[aid] = {
            "composite_score": score,
            "priority_score": bid.get("priority_score", 0.0),
            "urgency_level": bid.get("urgency_level", "routine"),
            "zone_vulnerability_index": vuln,
            "deprivation_score": bid.get("deprivation_score", 0.0),
            "resources_requested": bid.get("resources_requested", []),
            "rank": 0,
            "rationale": "",
        }

    # Rank agents per resource
    for resource, competing in conflict_map.items():
        ranked = sorted(competing, key=lambda a: scored_bids.get(a, {}).get("composite_score", 0), reverse=True)
        for rank, aid in enumerate(ranked, start=1):
            if aid in scored_bids:
                scored_bids[aid]["rank"] = rank

    # LLM mediator enriches rationales
    try:
        llm = ChatOpenAI(
            model=settings.llm_model,
            temperature=0.0,
            openai_api_key=settings.openai_api_key,
        ).bind_tools(MEDIATOR_TOOLS_LIST)

        from langchain_core.messages import SystemMessage, HumanMessage
        from agents.negotiation.bid_scoring import (
            MEDIATOR_SYSTEM_PROMPT,
            MEDIATOR_HUMAN_TEMPLATE,
            _apply_llm_rationales,
        )

        messages = [
            SystemMessage(content=MEDIATOR_SYSTEM_PROMPT),
            HumanMessage(content=MEDIATOR_HUMAN_TEMPLATE.format(
                bids_json=json.dumps(bids, indent=2),
                conflict_map=json.dumps(conflict_map, indent=2),
                active_leases=json.dumps(active_leases, indent=2),
            )),
        ]
        response = llm.invoke(messages)

        # Handle one round of tool calls if needed
        if response.tool_calls:
            from langchain_core.messages import ToolMessage
            from langgraph.prebuilt import ToolNode
            tool_node = ToolNode(MEDIATOR_TOOLS_LIST)
            tool_results = tool_node.invoke({"messages": messages + [response]})
            follow_up_messages = messages + [response] + tool_results.get("messages", [])
            response = llm.invoke(follow_up_messages)

        scored_bids = _apply_llm_rationales(response, scored_bids)
    except Exception as exc:
        logger.warning("Mediator LLM rationale enrichment failed", error=str(exc))

    update_context(
        conflict_map=conflict_map,
        declined_bids=declined_bids,
        scored_bids=scored_bids,
    )

    contested = [r for r, a in conflict_map.items() if len(a) > 1]
    return {
        "conflict_map": conflict_map,
        "declined_bids": declined_bids,
        "scored_bids": {
            aid: {
                "composite_score": round(v["composite_score"], 4),
                "urgency": v["urgency_level"],
                "deprivation": v["deprivation_score"],
                "rationale": v.get("rationale", ""),
            }
            for aid, v in scored_bids.items()
        },
        "auto_declined_resources": list(declined_bids.keys()),
        "contested_resources": contested,
        "uncontested_resources": [r for r in conflict_map if r not in contested],
        "summary": (
            f"Round {round_number}: {len(bids)} bids. "
            f"{len(declined_bids)} auto-declined. "
            f"{len(contested)} contested. "
            f"{len(conflict_map) - len(contested)} uncontested."
        ),
    }


@tool
def attempt_consensus() -> dict:
    """
    Attempt to allocate contested resources based on current bid scores.
    Returns allocation decisions, unresolved conflicts, and equity flags.

    Checks City Ordinance ORD-2021-017: any zone with denial_streak >= 3
    that is denied triggers an equity flag and forced escalation.

    Returns:
        Dict with allocations, unresolved, equity_flags, status.
    """
    ctx = get_context()
    scored_bids = ctx["scored_bids"]
    conflict_map = ctx["conflict_map"]
    bids = ctx["agent_bids"]
    current_round = ctx["negotiation_round"]
    max_rounds = settings.max_negotiation_rounds
    threshold = settings.deadlock_threshold

    allocations: dict[str, str] = {}
    unresolved: dict[str, list[str]] = {}
    zone_map = {bid["agent_id"]: bid["city_zone_id"] for bid in bids}

    for resource, competing_agents in conflict_map.items():
        if not competing_agents:
            continue
        agent_scores = {
            a: scored_bids.get(a, {}).get("composite_score", 0.0)
            for a in competing_agents
        }
        sorted_agents = sorted(agent_scores.items(), key=lambda x: x[1], reverse=True)
        if len(sorted_agents) == 1:
            allocations[resource] = sorted_agents[0][0]
        else:
            gap = sorted_agents[0][1] - sorted_agents[1][1]
            if gap > threshold:
                allocations[resource] = sorted_agents[0][0]
            else:
                unresolved[resource] = [a for a, _ in sorted_agents]

    granted_agents = set(allocations.values())
    denied_agents = {a for agents in conflict_map.values() for a in agents if a not in granted_agents}

    zones_granted = list({zone_map.get(a, a) for a in granted_agents})
    zones_denied = list({zone_map.get(a, a) for a in denied_agents})

    # ORD-2021-017 equity check
    equity_flags: list[str] = []
    for bid in bids:
        zone = zone_map.get(bid["agent_id"], bid["agent_id"])
        streak = bid.get("denial_streak", bid.get("consecutive_denials", 0))
        if streak >= 3 and zone in zones_denied:
            equity_flags.append(zone)

    if not unresolved and not equity_flags:
        status = "resolved"
    elif equity_flags or current_round >= max_rounds:
        status = "escalated"
    else:
        status = "negotiating"

    resolution = {
        "allocations": allocations,
        "unresolved": unresolved,
        "round": current_round,
        "equity_flags": equity_flags,
    }
    update_context(
        resolution=resolution,
        equity_flags=equity_flags,
    )

    return {
        "status": status,
        "allocations": allocations,
        "unresolved_resources": list(unresolved.keys()),
        "equity_flags": equity_flags,
        "zones_granted": zones_granted,
        "zones_denied": zones_denied,
        "requires_compromise": status == "negotiating",
        "requires_escalation": status == "escalated",
    }


@tool
def propose_compromise(unresolved_resources: list[str]) -> dict:
    """
    Generate LLM compromise proposals for the given unresolved resources.
    Used when bid scores are too close for automatic allocation.

    Args:
        unresolved_resources: List of resource IDs that need compromise.

    Returns:
        Dict with compromise proposals and summary.
    """
    from langchain_core.messages import HumanMessage, SystemMessage
    from langchain_openai import ChatOpenAI
    from agents.negotiation.compromise import (
        CompromiseProposal,
        COMPROMISE_SYSTEM,
        COMPROMISE_HUMAN,
    )

    ctx = get_context()
    scored_bids = ctx["scored_bids"]
    bids = ctx["agent_bids"]
    resolution = ctx.get("resolution") or {}
    unresolved = resolution.get("unresolved", {})
    current_round = ctx["negotiation_round"]

    if not unresolved_resources:
        return {"proposals": [], "summary": "No unresolved resources to compromise on."}

    llm = ChatOpenAI(
        model=settings.llm_model,
        temperature=0.2,
        openai_api_key=settings.openai_api_key,
    )
    structured_llm = llm.with_structured_output(CompromiseProposal)

    try:
        proposal: CompromiseProposal = structured_llm.invoke([
            SystemMessage(content=COMPROMISE_SYSTEM),
            HumanMessage(content=COMPROMISE_HUMAN.format(
                unresolved_resources=json.dumps(
                    {r: unresolved.get(r, []) for r in unresolved_resources}, indent=2
                ),
                scored_bids=json.dumps(scored_bids, indent=2),
                all_bids=json.dumps(bids, indent=2),
                round_number=current_round,
                max_rounds=settings.max_negotiation_rounds,
            )),
        ])

        proposals_list = [
            {
                "resource": p.resource,
                "type": p.type,
                "allocations": [{"agent_id": a.agent_id, "description": a.description} for a in p.allocations],
                "rationale": p.rationale,
            }
            for p in proposal.proposals
        ]

        updated_resolution = dict(resolution)
        updated_resolution["compromise_proposals"] = proposals_list
        update_context(
            resolution=updated_resolution,
            negotiation_round=current_round + 1,
        )

        return {
            "proposals": proposals_list,
            "summary": proposal.compromise_summary,
            "next_round": current_round + 1,
        }
    except Exception as exc:
        logger.error("Compromise generation failed", error=str(exc))
        update_context(negotiation_round=current_round + 1)
        return {
            "proposals": [],
            "summary": f"Compromise failed: {str(exc)}. Escalation recommended.",
            "error": str(exc),
        }


@tool
def escalate_to_human(reason: str) -> dict:
    """
    Trigger human escalation. Sets escalation_required=True and generates
    a brief for the operator.

    Args:
        reason: Why automated resolution failed (summary of the deadlock).

    Returns:
        Dict confirming escalation with the escalation brief.
    """
    from langchain_core.messages import HumanMessage, SystemMessage
    from langchain_openai import ChatOpenAI
    from agents.negotiation.deadlock import (
        ESCALATION_BRIEF_SYSTEM,
        ESCALATION_BRIEF_HUMAN,
    )

    ctx = get_context()
    bids = ctx["agent_bids"]
    scored = ctx["scored_bids"]
    resolution = ctx.get("resolution") or {}
    unresolved = resolution.get("unresolved", {})
    equity_flags = ctx.get("equity_flags", [])

    enriched_bids = [
        {**bid, "composite_score": scored.get(bid["agent_id"], {}).get("composite_score", 0.0)}
        for bid in bids
    ]

    try:
        llm = ChatOpenAI(
            model=settings.llm_model,
            temperature=0.0,
            openai_api_key=settings.openai_api_key,
        )
        response = llm.invoke([
            SystemMessage(content=ESCALATION_BRIEF_SYSTEM),
            HumanMessage(content=ESCALATION_BRIEF_HUMAN.format(
                unresolved=json.dumps(unresolved, indent=2),
                scored_bids_with_bids=json.dumps(enriched_bids, indent=2),
                negotiation_log="\n".join(ctx.get("negotiation_log", [])),
            )),
        ])
        brief = response.content
    except Exception:
        brief = (
            f"ESCALATION REQUIRED\n\n"
            f"Reason: {reason}\n"
            f"Deadlocked resources: {list(unresolved.keys())}\n"
            f"Equity flags: {equity_flags}\n"
            f"Competing agents: {[b.get('agent_id') for b in bids]}"
        )

    update_context(
        resolution={
            **(ctx.get("resolution") or {}),
            "escalation_reason": reason,
            "equity_flags": equity_flags,
        }
    )

    logger.warning("Human escalation triggered by negotiation agent", reason=reason)

    return {
        "escalation_required": True,
        "escalation_brief": brief,
        "resolution_status": "escalated",
        "equity_flags": equity_flags,
    }


@tool
def write_final_allocation(resolution_summary: str = "") -> dict:
    """
    Materialise the final lease allocations from the resolved conflict map.
    Writes new ResourceLease objects into the lease registry.

    Call this ONLY when attempt_consensus returns status='resolved'.

    Args:
        resolution_summary: Optional summary of how resolution was reached.

    Returns:
        Dict with final_leases, zones_granted, zones_denied.
    """
    from state.models import make_lease
    from memory.lease_registry import register_lease

    ctx = get_context()
    resolution = ctx.get("resolution") or {}
    allocations: dict[str, str] = resolution.get("allocations", {})
    bids = ctx["agent_bids"]
    bid_map = {b["agent_id"]: b for b in bids}
    active_leases = dict(ctx["active_leases"])

    zones_granted: list[str] = []

    def _urgency_to_priority(urgency: str) -> int:
        return {"critical": 1, "elevated": 2, "routine": 3}.get(urgency, 3)

    for resource_id, winning_agent_id in allocations.items():
        winning_bid = bid_map.get(winning_agent_id)
        if not winning_bid:
            continue

        duration = winning_bid.get("duration_minutes", 60)
        lease = make_lease(
            resource_id=resource_id,
            holder_agent=winning_agent_id,
            holder_zone_id=winning_bid["city_zone_id"],
            priority_level=_urgency_to_priority(winning_bid.get("urgency_level", "routine")),
            duration_minutes=duration,
            reason=winning_bid.get("justification", "Negotiation agent allocation"),
        )
        active_leases[resource_id] = lease
        register_lease(lease)
        zones_granted.append(winning_bid["city_zone_id"])

    all_zones = {b["city_zone_id"] for b in bids}
    granted_zones_set = set(zones_granted)
    zones_denied = list(all_zones - granted_zones_set)

    update_context(active_leases=active_leases)

    return {
        "final_leases": {
            rid: {
                "holder": l["holder_agent"],
                "zone": l["holder_zone_id"],
                "duration_minutes": l["duration_minutes"],
                "expires_at": l.get("expires_at"),
            }
            for rid, l in active_leases.items()
        },
        "zones_granted": list(granted_zones_set),
        "zones_denied": zones_denied,
        "resolution_status": "resolved",
        "summary": resolution_summary or f"Allocated {len(allocations)} resource(s).",
    }
