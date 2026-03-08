"""
NegotiationState — state for the negotiation subgraph.
LTMWriterState — state for the LTM Writer subgraph.

Both are subsets of OrchestratorState so LangGraph maps shared fields
automatically when compiled subgraphs are used as orchestrator nodes.
"""
import operator
from typing import Annotated, Optional
from typing_extensions import TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages

from state.models import AgentBid, CityEvent, ResourceLease


class NegotiationState(TypedDict):
    """State for the fairness-aware negotiation subgraph."""

    agent_bids: list[AgentBid]
    conflict_map: dict[str, list[str]]
    scored_bids: dict
    negotiation_round: int
    negotiation_log: Annotated[list[str], operator.add]
    active_leases: dict[str, ResourceLease]
    zones_granted_this_round: list[str]
    zones_denied_this_round: list[str]
    escalation_required: bool
    escalation_brief: Optional[str]
    operator_decision: Optional[str]
    resolution: Optional[dict]
    resolution_status: str
    equity_flags: list[str]         # zone_ids with denial_streak >= 3 that were denied
    declined_bids: dict[str, str]   # resource_id -> reason (auto-declined for active leases)
    mediator_messages: Annotated[list[BaseMessage], add_messages]
    messages: Annotated[list[BaseMessage], add_messages]


class LTMWriterState(TypedDict):
    """State for the LTM Writer subgraph that persists negotiation outcomes."""

    resolution: Optional[dict]
    active_leases: dict[str, ResourceLease]
    zones_granted_this_round: list[str]
    zones_denied_this_round: list[str]
    resolution_status: str
    parsed_events: list[CityEvent]
    agent_bids: list[AgentBid]
    scored_bids: dict
    negotiation_log: Annotated[list[str], operator.add]
    escalation_required: bool
    escalation_brief: Optional[str]
    operator_decision: Optional[str]
    equity_flags: list[str]         # zone_ids with denial_streak >= 3 that were denied
