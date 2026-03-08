"""
compromise_node — LLM-driven compromise attempt for unresolved resources.

When scores are too close for automatic allocation, the mediator LLM
proposes creative compromise solutions:
  - Time-sharing (alternating access)
  - Partial allocation (if can_partial=True)
  - Resource splitting (different sub-resources to each agent)
  - Priority scheduling (one agent now, one later)

After compromise, loops back to bid_scoring_node for re-evaluation.
"""
import json

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from config.logging_config import get_logger
from config.settings import settings
from state.negotiation_state import NegotiationState

logger = get_logger(__name__)


class CompromiseAllocation(BaseModel):
    """Allocation for one agent in a compromise proposal."""
    agent_id: str = Field(description="The agent receiving this allocation")
    description: str = Field(description="Description of what this agent receives")


class CompromiseSingleProposal(BaseModel):
    """A single compromise proposal for one resource."""
    resource: str = Field(description="The resource ID being compromised on")
    type: str = Field(description="One of: time_share, partial, split, schedule")
    allocations: list[CompromiseAllocation] = Field(
        description="List of per-agent allocations in this compromise"
    )
    rationale: str = Field(description="Why this compromise is fair")


class CompromiseProposal(BaseModel):
    """Structured compromise proposal from the mediator LLM."""

    proposals: list[CompromiseSingleProposal] = Field(
        description="List of compromise proposals, one per unresolved resource"
    )
    compromise_summary: str = Field(
        description="Brief summary of the overall compromise strategy"
    )


COMPROMISE_SYSTEM = """You are the AUIN Mediator attempting to resolve a resource allocation deadlock.

The following resources have competing bids with scores too close to auto-allocate.
Propose creative compromises that:
1. Respect both agents' minimum needs
2. Are technically feasible
3. Prioritize the more deprived zone where possible

Compromise types available:
- time_share: Agents take turns accessing the resource
- partial: Give each agent a fraction of the resource (only if can_partial=True)
- split: Assign different sub-resources to each agent
- schedule: First priority now, second priority after N minutes

Output structured JSON with your proposals."""

COMPROMISE_HUMAN = """UNRESOLVED RESOURCES:
{unresolved_resources}

CURRENT BID SCORES:
{scored_bids}

ALL BIDS (including fairness context):
{all_bids}

CURRENT ROUND: {round_number} / {max_rounds}

Propose compromises for each unresolved resource.
If compromise is truly impossible (both agents need exclusive immediate access),
mark it as requiring human escalation."""


def compromise_node(state: NegotiationState) -> dict:
    """
    LLM mediator attempts compromise on unresolved resources.
    Updates agent_bids to reflect compromise terms, then re-scores.
    """
    resolution = state.get("resolution", {})
    unresolved = resolution.get("unresolved", {}) if resolution else {}
    current_round = state.get("negotiation_round", 1)

    if not unresolved:
        logger.info("No unresolved resources — skipping compromise")
        return {"negotiation_log": ["Compromise skipped: no unresolved resources."]}

    logger.info("Compromise attempt", round=current_round, unresolved=list(unresolved.keys()))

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
                unresolved_resources=json.dumps(unresolved, indent=2),
                scored_bids=json.dumps(state.get("scored_bids", {}), indent=2),
                all_bids=json.dumps(state.get("agent_bids", []), indent=2),
                round_number=current_round,
                max_rounds=settings.max_negotiation_rounds,
            )),
        ])

        log_entry = (
            f"Round {current_round} compromise: "
            f"{len(proposal.proposals)} proposals generated for "
            f"{list(unresolved.keys())}"
        )

        # Apply compromise proposals to resolution (convert to serializable dicts)
        updated_resolution = dict(resolution)
        updated_resolution["compromise_proposals"] = [
            {
                "resource": p.resource,
                "type": p.type,
                "allocations": [{"agent_id": a.agent_id, "description": a.description} for a in p.allocations],
                "rationale": p.rationale,
            }
            for p in proposal.proposals
        ]

        logger.info("Compromise proposals generated", count=len(proposal.proposals))
        print(f"\n  ── Compromise Round {current_round} ──")
        print(f"  Mediator proposed {len(proposal.proposals)} compromise(s):")
        for p in proposal.proposals:
            print(f"     {p.resource} [{p.type}]: {p.rationale[:80]}")
        print()

        return {
            "resolution": updated_resolution,
            "negotiation_round": current_round + 1,   # advance round counter
            "mediator_messages": [],                   # reset so bid_scoring re-runs LLM
            "negotiation_log": [log_entry],
        }

    except Exception as e:
        logger.error("Compromise generation failed", error=str(e))
        return {
            "resolution_status": "escalated",
            "negotiation_round": current_round + 1,
            "mediator_messages": [],
            "negotiation_log": [
                f"Round {current_round} compromise FAILED: {str(e)} — escalating."
            ],
        }
