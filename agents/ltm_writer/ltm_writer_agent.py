"""
LTM writer agent using create_react_agent.

Replaces build_ltm_writer_subgraph() with a true agent.
The agent persists negotiation outcomes to long-term memory by calling tools
in a deterministic sequence enforced by the system prompt.

Tool call order:
  1. summarize_outcome         — always
  2. update_zone_ledger        — always
  3. update_agent_reputation   — always
  4. write_to_vector_store     — always
  5. write_postmortem          — only for escalated/failed/equity-flagged
"""
from functools import lru_cache

from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent

from agents.ltm_writer.tools import (
    load_ltm_context,
    summarize_outcome,
    update_agent_reputation,
    update_zone_ledger,
    write_postmortem,
    write_to_vector_store,
)
from config.logging_config import get_logger
from config.settings import settings
from memory.checkpointers import get_agent_checkpointer, make_agent_config

logger = get_logger(__name__)

LTM_SYSTEM_PROMPT = """You are the AUIN LTM Writer Agent. Your job is to persist negotiation outcomes
to long-term memory so future negotiations can learn from past decisions.

Follow this EXACT sequence:

STEP 1: Call summarize_outcome to generate an embeddable summary.
STEP 2: Call update_zone_ledger to update deprivation scores.
STEP 3: Call update_agent_reputation to update win/loss stats.
STEP 4: Call write_to_vector_store to store the outcome for future retrieval.
STEP 5 (CONDITIONAL): Call write_postmortem ONLY if the resolution_status is
        'escalated' or 'failed', or if equity_flags is not empty.
        Provide: failure_mode (brief classification), root_cause (analysis),
        recommendations (list of improvements).

After completing the sequence, stop.
"""


@lru_cache(maxsize=1)
def build_ltm_writer_agent():
    """Build and cache the LTM writer create_react_agent."""
    llm = ChatOpenAI(
        model=settings.llm_model,
        temperature=0.0,
        openai_api_key=settings.openai_api_key,
    )

    tools = [
        summarize_outcome,
        update_zone_ledger,
        update_agent_reputation,
        write_to_vector_store,
        write_postmortem,
    ]

    checkpointer = get_agent_checkpointer("ltm_writer")

    agent = create_react_agent(
        model=llm,
        tools=tools,
        prompt=LTM_SYSTEM_PROMPT,
        checkpointer=checkpointer,
    )

    logger.info("LTM writer agent built")
    return agent


def run_ltm_writer_agent(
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
    thread_id: str,
) -> None:
    """
    Run the LTM writer agent to persist this negotiation's outcome.

    This function is fire-and-forget from the orchestrator's perspective —
    it writes to the DB and logs, but does not update OrchestratorState.
    """
    load_ltm_context(
        resolution=resolution,
        agent_bids=agent_bids,
        parsed_events=parsed_events,
        scored_bids=scored_bids,
        zones_granted=zones_granted,
        zones_denied=zones_denied,
        resolution_status=resolution_status,
        escalation_required=escalation_required,
        escalation_brief=escalation_brief,
        operator_decision=operator_decision,
        negotiation_log=negotiation_log,
        equity_flags=equity_flags,
        active_leases=active_leases,
    )

    needs_postmortem = (
        escalation_required
        or resolution_status in ("failed", "escalated")
        or bool(equity_flags)
    )

    agent = build_ltm_writer_agent()
    config = make_agent_config(thread_id, "ltm_writer")

    input_state = {
        "messages": [
            {
                "role": "user",
                "content": (
                    f"Persist the negotiation outcome.\n"
                    f"Resolution status: {resolution_status}\n"
                    f"Was escalated: {escalation_required}\n"
                    f"Zones granted: {zones_granted}\n"
                    f"Zones denied: {zones_denied}\n"
                    f"Equity flags: {equity_flags}\n"
                    f"Needs postmortem: {needs_postmortem}\n"
                    f"Agents: {[b.get('agent_id') for b in agent_bids]}\n"
                    f"Begin LTM write sequence now."
                ),
            }
        ]
    }

    logger.info(
        "LTM writer agent starting",
        resolution_status=resolution_status,
        needs_postmortem=needs_postmortem,
    )

    try:
        agent.invoke(input_state, config=config)
        logger.info("LTM writer agent complete")
    except Exception as exc:
        logger.error("LTM writer agent failed", error=str(exc))
