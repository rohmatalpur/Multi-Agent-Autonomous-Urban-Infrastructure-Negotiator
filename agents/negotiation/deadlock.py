"""
deadlock_escalation_node — Prepares the operator escalation brief.

Called when max negotiation rounds are exhausted with unresolved conflicts.
Creates a structured, actionable brief for the human operator containing:
  - Summary of the deadlock situation
  - All competing bids with scores and fairness context
  - Recommended allocation (based on composite scores)
  - Key trade-offs the operator should consider
"""
import json

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from config.logging_config import get_logger
from config.settings import settings
from state.negotiation_state import NegotiationState

logger = get_logger(__name__)

ESCALATION_BRIEF_SYSTEM = """You are the AUIN Mediator preparing an escalation brief for a human operator.

The automated negotiation system has failed to reach consensus after the maximum number of rounds.
You must produce a clear, actionable brief that helps the operator make a quick decision.

Structure your brief as:
1. SITUATION: What happened (1-2 sentences)
2. DEADLOCK: Which resources are contested and why automatic resolution failed
3. COMPETING CLAIMS: For each deadlocked resource, describe each agent's claim
4. RECOMMENDATION: Your recommended allocation based on the scoring rubric
5. TRADE-OFFS: Key considerations the operator should weigh
6. URGENCY: Time sensitivity of this decision"""

ESCALATION_BRIEF_HUMAN = """DEADLOCKED RESOURCES:
{unresolved}

ALL BIDS WITH SCORES:
{scored_bids_with_bids}

NEGOTIATION LOG:
{negotiation_log}

Produce the operator escalation brief now."""


def deadlock_escalation_node(state: NegotiationState) -> dict:
    """
    Generate a structured operator brief and set escalation_required=True.
    The orchestrator will route to human_escalation_node (interrupt).
    """
    resolution = state.get("resolution", {})
    unresolved = resolution.get("unresolved", {}) if resolution else state.get("conflict_map", {})

    logger.warning(
        "DEADLOCK — escalating to human operator",
        unresolved_resources=list(unresolved.keys()),
        round=state.get("negotiation_round"),
    )

    # Merge bids with their scores for the brief
    bids = state.get("agent_bids", [])
    scored = state.get("scored_bids", {})
    enriched_bids = [
        {**bid, "composite_score": scored.get(bid["agent_id"], {}).get("composite_score", 0.0)}
        for bid in bids
    ]

    # Generate LLM escalation brief
    escalation_brief = _generate_brief(state, unresolved, enriched_bids)

    log_entry = (
        f"DEADLOCK after {state.get('negotiation_round', 0)} rounds. "
        f"Escalating to human operator. "
        f"Unresolved: {list(unresolved.keys())}"
    )

    logger.info("Escalation brief prepared", brief_length=len(escalation_brief))

    return {
        "escalation_required": True,
        "escalation_brief": escalation_brief,
        "resolution_status": "escalated",
        "negotiation_log": [log_entry],
    }


def _generate_brief(state: NegotiationState, unresolved: dict, enriched_bids: list) -> str:
    """Generate the human-readable operator brief via LLM."""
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
                negotiation_log="\n".join(state.get("negotiation_log", [])),
            )),
        ])
        return response.content
    except Exception as e:
        logger.error("Brief generation failed", error=str(e))
        return (
            f"ESCALATION REQUIRED\n\n"
            f"Deadlocked resources: {list(unresolved.keys())}\n"
            f"Competing agents: {[b.get('agent_id') for b in enriched_bids]}\n\n"
            f"Please review scored_bids and agent_bids for full context.\n"
            f"Error generating detailed brief: {str(e)}"
        )
