"""
bid_scoring_node — LLM mediator that applies the 4-layer scoring rubric.

Blueprint v3 four-layer scoring rubric:
  Layer 2+3  Urgency + Impact:      35% weight (SCORING_WEIGHTS['urgency'])
  Layer 4    Deprivation/Fairness:  25% weight (SCORING_WEIGHTS['fairness'])
  Layer 5    Vulnerability Index:   25% weight (SCORING_WEIGHTS['vulnerability'])
  Precedent  Prior decisions:       15% weight (SCORING_WEIGHTS['precedent'])

Blueprint v3 changes:
  - Mediator tools from tools/registry.MEDIATOR_TOOLS_LIST (city policy, equity index,
    resource availability) replace the old MEDIATOR_TOOLS from memory/tools.py
  - Uses state['mediator_messages'] channel (separate from state['messages'])
    so mediator tool traffic doesn't pollute the orchestrator message stream
  - ToolNode in the negotiation graph handles tool execution
  - bid field names updated for v3 (denial_streak, zone_vulnerability_index, etc.)
"""
import json
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from config.logging_config import get_logger
from config.settings import settings
from langchain_openai import ChatOpenAI
from memory.deprivation import compute_composite_bid_score
from state.models import AgentBid
from state.negotiation_state import NegotiationState
from tools.registry import MEDIATOR_TOOLS_LIST

logger = get_logger(__name__)

MEDIATOR_SYSTEM_PROMPT = """You are the AUIN Mediator — a fairness-aware resource allocation judge.

Your job is to score each agent's bid using the following 4-layer rubric:

SCORING RUBRIC (total = 1.0):
  35% — Urgency & Impact (Layer 2+3): How urgent is the request? What happens if denied?
  25% — Deprivation/Fairness (Layer 4): How historically underserved has this zone been?
  25% — Vulnerability Index (Layer 5): How structurally vulnerable is this zone?
  15% — Precedent: How well does this bid align with past operator decisions and city policy?

CRITICAL PRINCIPLES:
  - Deprivation has equal weight to vulnerability. A low-revenue zone with 5 consecutive
    denials can legitimately outbid a wealthier zone with only marginally stronger need.
  - Check city policy (especially ORD-2021-017) for equity ordinance requirements.
  - Use get_resource_availability to verify resources are actually available.
  - Use query_zone_equity_index for equity flags that may require escalation.

Use the available tools to retrieve city policy, equity indices, and resource status.
Then score each bid and provide a brief rationale."""

MEDIATOR_HUMAN_TEMPLATE = """CURRENT BIDS TO SCORE:
{bids_json}

CONFLICT MAP (resource → competing agents):
{conflict_map}

ACTIVE LEASES:
{active_leases}

Score each bid. For each resource in conflict, rank the competing agents.
Use tools to check city policy and equity data before finalizing scores.
Return a JSON object: {{agent_id: {{"composite_score": float, "rank": int, "rationale": str, "precedent_score": float}}}}"""


def bid_scoring_node(state: NegotiationState) -> dict:
    """
    Score all bids using programmatic formula + LLM rationale with mediator tools.

    Blueprint v3: uses state['mediator_messages'] for the tool loop channel.
    When mediator_messages contains an AI message with tool_calls, LangGraph
    routes to the mediator ToolNode, which routes back here after execution.
    """
    bids = state.get("agent_bids", [])

    if not bids:
        logger.warning("bid_scoring_node called with no bids")
        return {
            "scored_bids": {},
            "negotiation_log": ["No bids to score."],
            "mediator_messages": [],
        }

    # ── Step 1: Compute deterministic composite scores ──────────────
    scored_bids: dict[str, Any] = {}
    for bid in bids:
        agent_id = bid["agent_id"]
        # Support both v2 and v3 field names
        vulnerability = bid.get("zone_vulnerability_index", bid.get("vulnerability_index", 0.0))
        composite_score = compute_composite_bid_score(
            priority_score=bid.get("priority_score", 0.0),
            urgency_level=bid.get("urgency_level", "routine"),
            vulnerability_index=vulnerability,
            deprivation_score=bid.get("deprivation_score", 0.0),
            precedent_score=0.5,  # neutral default; overwritten by LLM below
        )
        scored_bids[agent_id] = {
            "composite_score": composite_score,
            "priority_score": bid.get("priority_score", 0.0),
            "urgency_level": bid.get("urgency_level", "routine"),
            "zone_vulnerability_index": vulnerability,
            "deprivation_score": bid.get("deprivation_score", 0.0),
            "resources_requested": bid.get("resources_requested", []),
            "rank": 0,  # set below
            "rationale": "",  # filled by LLM
        }

    # ── Step 2: Rank agents per resource ────────────────────────────
    conflict_map = state.get("conflict_map", {})
    for resource, competing_agents in conflict_map.items():
        ranked = sorted(
            competing_agents,
            key=lambda aid: scored_bids.get(aid, {}).get("composite_score", 0.0),
            reverse=True,
        )
        for rank, agent_id in enumerate(ranked, start=1):
            if agent_id in scored_bids:
                scored_bids[agent_id]["rank"] = rank

    # ── Step 3: LLM mediator tool loop via mediator_messages ────────
    mediator_messages = list(state.get("mediator_messages") or [])

    # Check if we're mid-tool-loop (ToolNode appended ToolMessages)
    from langchain_core.messages import ToolMessage
    has_pending_tools = mediator_messages and isinstance(
        mediator_messages[-1], ToolMessage
    )

    # If the last message is a completed AIMessage (no tool_calls), this is a
    # stale mediator_messages list carried over from a previous compromise round.
    # Reset it so we run a fresh LLM call for the new round.
    if mediator_messages and isinstance(mediator_messages[-1], AIMessage):
        if not getattr(mediator_messages[-1], "tool_calls", None):
            mediator_messages = []
            has_pending_tools = False

    if not mediator_messages or has_pending_tools:
        # Either first invocation or continuing after tool execution
        llm = ChatOpenAI(
            model=settings.llm_model,
            temperature=0.0,
            openai_api_key=settings.openai_api_key,
        ).bind_tools(MEDIATOR_TOOLS_LIST)

        if not mediator_messages:
            # First call: inject system + human message
            mediator_messages = [
                SystemMessage(content=MEDIATOR_SYSTEM_PROMPT),
                HumanMessage(
                    content=MEDIATOR_HUMAN_TEMPLATE.format(
                        bids_json=json.dumps(bids, indent=2),
                        conflict_map=json.dumps(conflict_map, indent=2),
                        active_leases=json.dumps(
                            {k: v for k, v in (state.get("active_leases") or {}).items()},
                            indent=2,
                        ),
                    )
                ),
            ]

        response: AIMessage = llm.invoke(mediator_messages)  # type: ignore[assignment]

        if response.tool_calls:
            # ToolNode will execute; return mediator_messages update so ToolNode
            # can append ToolMessage(s) and route back here
            logger.debug(
                "Mediator making tool calls",
                tool_calls=[tc["name"] for tc in response.tool_calls],
            )
            return {"mediator_messages": [response]}

        # No tool_calls — final mediator pass
        scored_bids = _apply_llm_rationales(response, scored_bids)

        log_entry = (
            "Bid scoring complete. Scores: "
            + ", ".join(
                f"{aid}={v['composite_score']:.3f}" for aid, v in scored_bids.items()
            )
        )
        logger.info(
            "Bid scoring complete",
            agent_count=len(scored_bids),
            scores={aid: round(v["composite_score"], 3) for aid, v in scored_bids.items()},
        )
        _print_scoring_table(scored_bids)

        return {
            "scored_bids": scored_bids,
            "negotiation_log": [log_entry],
            "mediator_messages": [response],
        }

    # Fallback: mediator_messages has content but no pending tools
    log_entry = (
        "Bid scoring complete (fallback). Scores: "
        + ", ".join(
            f"{aid}={v['composite_score']:.3f}" for aid, v in scored_bids.items()
        )
    )
    return {
        "scored_bids": scored_bids,
        "negotiation_log": [log_entry],
    }


def _print_scoring_table(scored_bids: dict) -> None:
    """Print a human-readable bid scoring table to stdout."""
    W = 70
    ranked = sorted(scored_bids.items(), key=lambda x: x[1].get("composite_score", 0), reverse=True)
    print(f"\n  {'─' * W}")
    print(f"  {'BID SCORING RESULTS':^{W}}")
    print(f"  {'─' * W}")
    print(f"  {'Rank':<5} {'Agent':<18} {'Score':>6}  {'Urgency':<12} {'Deprivation':>11}  {'Resources'}")
    print(f"  {'─'*5} {'─'*18} {'─'*6}  {'─'*12} {'─'*11}  {'─'*20}")
    for rank, (agent_id, scores) in enumerate(ranked, start=1):
        resources = ", ".join(scores.get("resources_requested", []))
        print(
            f"  #{rank:<4} {agent_id:<18} {scores['composite_score']:>6.3f}"
            f"  {scores.get('urgency_level','?'):<12}"
            f" {scores.get('deprivation_score', 0):>11.3f}"
            f"  {resources[:30]}"
        )
        rationale = scores.get("rationale", "")
        if rationale:
            print(f"  {'':5} {'Rationale:':<18} {rationale[:55]}")
    print(f"  {'─' * W}\n")


def _apply_llm_rationales(response: AIMessage, scored_bids: dict) -> dict:
    """Extract rationales and precedent_scores from LLM response and update scored_bids."""
    content = response.content if isinstance(response.content, str) else ""
    try:
        import re
        json_match = re.search(r"\{.*\}", content, re.DOTALL)
        if json_match:
            rationale_data = json.loads(json_match.group())
            for agent_id, data in rationale_data.items():
                if agent_id in scored_bids and isinstance(data, dict):
                    scored_bids[agent_id]["rationale"] = data.get("rationale", "")
                    precedent_score = float(data.get("precedent_score", 0.5))
                    # Recompute composite with actual precedent_score from LLM
                    from memory.deprivation import compute_composite_bid_score
                    scored_bids[agent_id]["composite_score"] = compute_composite_bid_score(
                        priority_score=scored_bids[agent_id]["priority_score"],
                        urgency_level=scored_bids[agent_id]["urgency_level"],
                        vulnerability_index=scored_bids[agent_id]["zone_vulnerability_index"],
                        deprivation_score=scored_bids[agent_id]["deprivation_score"],
                        precedent_score=precedent_score,
                    )
    except Exception:
        pass  # Rationales are optional enrichment
    return scored_bids
