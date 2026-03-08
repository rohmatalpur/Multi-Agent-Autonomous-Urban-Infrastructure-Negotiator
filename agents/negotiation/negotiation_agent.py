"""
Negotiation agent using create_react_agent.

Replaces the negotiation subgraph's StateGraph with a true LangGraph agent.
The mediator LLM orchestrates tool calls to resolve resource conflicts fairly.

Tool call sequence (enforced by system prompt):
  1. detect_conflicts_and_score  — always first
  2. attempt_consensus           — try allocation
  3. propose_compromise          — if negotiating (scores too close)
  4. attempt_consensus           — re-score after compromise
  5. escalate_to_human           — if deadlocked or equity violation
  6. write_final_allocation      — only when status=resolved
"""
import json
from functools import lru_cache

from langchain_core.messages import ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent

from agents.negotiation.context import get_context, load_negotiation_context, update_context
from agents.negotiation.tools import (
    attempt_consensus,
    detect_conflicts_and_score,
    escalate_to_human,
    propose_compromise,
    write_final_allocation,
)
from config.logging_config import get_logger
from config.settings import settings
from memory.checkpointers import get_agent_checkpointer, make_agent_config

logger = get_logger(__name__)

NEGOTIATION_SYSTEM_PROMPT = """You are the AUIN Mediator Agent — a fairness-aware resource allocation mediator.

Your job is to fairly resolve competing resource requests from city infrastructure agents
using the 4-layer scoring rubric:
  35% — Urgency & Impact
  25% — Deprivation/Fairness (ORD-2021-017 equity protection)
  25% — Zone Vulnerability
  15% — Precedent alignment

TOOL SEQUENCE — follow this exactly:

STEP 1: Call detect_conflicts_and_score to find conflicts and score all bids.
STEP 2: Call attempt_consensus to allocate clear winners.
STEP 3 (if requires_compromise=True): Call propose_compromise with the unresolved resource list.
        Then call attempt_consensus again to re-evaluate.
        Repeat at most once more, then escalate.
STEP 4 (if requires_escalation=True or equity_flags not empty):
        Call escalate_to_human with the reason.
        Do NOT call write_final_allocation after escalation.
STEP 5 (if status=resolved): Call write_final_allocation to materialise leases.

EQUITY RULE (ORD-2021-017): If any zone with denial_streak >= 3 is denied this round,
attempt_consensus will set requires_escalation=True. You MUST escalate — do not try to
force a resolution instead.

IMPORTANT: Once write_final_allocation or escalate_to_human is called, STOP immediately.
Do not call any more tools after the final action.
"""


@lru_cache(maxsize=1)
def build_negotiation_agent():
    """Build and cache the negotiation create_react_agent."""
    llm = ChatOpenAI(
        model=settings.llm_model,
        temperature=0.0,
        openai_api_key=settings.openai_api_key,
    )

    tools = [
        detect_conflicts_and_score,
        attempt_consensus,
        propose_compromise,
        escalate_to_human,
        write_final_allocation,
    ]

    checkpointer = get_agent_checkpointer("negotiation")

    agent = create_react_agent(
        model=llm,
        tools=tools,
        prompt=NEGOTIATION_SYSTEM_PROMPT,
        checkpointer=checkpointer,
    )

    logger.info("Negotiation agent built", tool_count=len(tools))
    return agent


def _extract_negotiation_result(messages: list) -> dict:
    """
    Extract the final result from the agent's message history.
    Priority: write_final_allocation result > escalate_to_human result > context.
    """
    ctx = get_context()

    for msg in reversed(messages):
        if not isinstance(msg, ToolMessage):
            continue
        tool_name = getattr(msg, "name", "") or ""
        try:
            content = json.loads(msg.content) if isinstance(msg.content, str) else msg.content
        except (json.JSONDecodeError, TypeError):
            continue

        if "write_final_allocation" in tool_name and isinstance(content, dict):
            return {
                "resolution": {
                    **(ctx.get("resolution") or {}),
                    "allocations": (ctx.get("resolution") or {}).get("allocations", {}),
                    "final_leases": content.get("final_leases", {}),
                },
                "active_leases": ctx.get("active_leases", {}),
                "zones_granted_this_round": content.get("zones_granted", []),
                "zones_denied_this_round": content.get("zones_denied", []),
                "resolution_status": "resolved",
                "escalation_required": False,
                "escalation_brief": None,
                "conflict_map": ctx.get("conflict_map", {}),
                "scored_bids": ctx.get("scored_bids", {}),
                "declined_bids": ctx.get("declined_bids", {}),
                "equity_flags": ctx.get("equity_flags", []),
                "negotiation_log": ctx.get("negotiation_log", []),
            }

        if "escalate_to_human" in tool_name and isinstance(content, dict):
            return {
                "resolution": ctx.get("resolution"),
                "active_leases": ctx.get("active_leases", {}),
                "zones_granted_this_round": [],
                "zones_denied_this_round": [],
                "resolution_status": "escalated",
                "escalation_required": True,
                "escalation_brief": content.get("escalation_brief", ""),
                "conflict_map": ctx.get("conflict_map", {}),
                "scored_bids": ctx.get("scored_bids", {}),
                "declined_bids": ctx.get("declined_bids", {}),
                "equity_flags": content.get("equity_flags", []),
                "negotiation_log": ctx.get("negotiation_log", []),
            }

    # Fallback: return whatever context has
    return {
        "resolution": ctx.get("resolution"),
        "active_leases": ctx.get("active_leases", {}),
        "zones_granted_this_round": [],
        "zones_denied_this_round": [],
        "resolution_status": "failed",
        "escalation_required": False,
        "escalation_brief": None,
        "conflict_map": ctx.get("conflict_map", {}),
        "scored_bids": ctx.get("scored_bids", {}),
        "declined_bids": ctx.get("declined_bids", {}),
        "equity_flags": ctx.get("equity_flags", []),
        "negotiation_log": ctx.get("negotiation_log", []),
    }


def run_negotiation_agent(
    agent_bids: list,
    active_leases: dict,
    negotiation_round: int,
    thread_id: str,
    declined_bids: dict | None = None,
) -> dict:
    """
    Run the negotiation agent for one negotiation cycle.

    Args:
        agent_bids: List of AgentBid dicts from domain agents.
        active_leases: Currently active resource leases.
        negotiation_round: Current round number.
        thread_id: Parent thread ID (negotiation agent gets namespaced thread).
        declined_bids: Pre-existing declined bids from lease check.

    Returns:
        Dict with resolution, active_leases, scored_bids, escalation info.
    """
    # Populate context store so tools can read large state
    load_negotiation_context(
        agent_bids=agent_bids,
        active_leases=active_leases,
        negotiation_round=negotiation_round,
        declined_bids=declined_bids or {},
    )

    agent = build_negotiation_agent()
    config = make_agent_config(thread_id, "negotiation")

    agent_ids = [b.get("agent_id", "?") for b in agent_bids]
    input_state = {
        "messages": [
            {
                "role": "user",
                "content": (
                    f"Resolve resource allocation for round {negotiation_round}.\n"
                    f"Agents bidding: {agent_ids}\n"
                    f"Total bids: {len(agent_bids)}\n"
                    f"Active leases: {list(active_leases.keys())}\n"
                    f"Begin mediation now."
                ),
            }
        ]
    }

    logger.info(
        "Negotiation agent starting",
        round=negotiation_round,
        agent_count=len(agent_bids),
        active_leases=list(active_leases.keys()),
    )

    try:
        result = agent.invoke(input_state, config=config)
        messages = result.get("messages", [])
        outcome = _extract_negotiation_result(messages)

        logger.info(
            "Negotiation agent complete",
            status=outcome.get("resolution_status"),
            escalated=outcome.get("escalation_required"),
            leases=list((outcome.get("active_leases") or {}).keys()),
        )
        return outcome

    except Exception as exc:
        logger.error("Negotiation agent failed", error=str(exc))
        return {
            "resolution": None,
            "active_leases": active_leases,
            "zones_granted_this_round": [],
            "zones_denied_this_round": [],
            "resolution_status": "failed",
            "escalation_required": False,
            "escalation_brief": None,
            "conflict_map": {},
            "scored_bids": {},
            "declined_bids": declined_bids or {},
            "equity_flags": [],
            "negotiation_log": [f"Negotiation agent error: {str(exc)}"],
        }
