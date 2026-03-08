"""
OrchestratorState — top-level graph state (Short-Term Memory).
MemorySaver checkpointer persists this across invocations within the same thread_id,
keeping incident context alive across human operator interactions.
"""
import operator
from typing import Annotated, Optional
from typing_extensions import TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages

from state.models import AgentBid, CityEvent, ResourceLease


class OrchestratorState(TypedDict):
    """Short-term memory for a full negotiation run."""

    # --- Input ---
    raw_event_input: str
    parsed_events: list[CityEvent]
    affected_agents: list[str]
    affected_zones: list[str]

    # --- Domain Agent Bids ---
    # operator.add accumulates bids from parallel fan-out
    agent_bids: Annotated[list[AgentBid], operator.add]
    agent_scratchpads: dict[str, str]   # agent_id -> reasoning scratchpad

    # --- Negotiation Tracking ---
    negotiation_round: int
    conflict_map: dict[str, list[str]]  # resource_id -> [competing agent_ids]
    scored_bids: dict                   # agent_id -> {"score": float, "rank": int}
    negotiation_log: Annotated[list[str], operator.add]

    # --- Resource Leases ---
    active_leases: dict[str, ResourceLease]   # resource_id -> ResourceLease
    expired_leases: list[ResourceLease]

    # --- Resolution Tracking ---
    zones_granted_this_round: list[str]
    zones_denied_this_round: list[str]

    # --- Negotiation state (written by negotiation_agent_node) ---
    equity_flags: list[str]             # zone_ids flagged under ORD-2021-017

    # --- Escalation ---
    escalation_required: bool
    escalation_brief: Optional[str]
    operator_decision: Optional[str]

    # --- Final Output ---
    resolution: Optional[dict]
    resolution_status: str  # 'pending' | 'resolved' | 'escalated' | 'failed' | 'out_of_domain'
    out_of_domain_response: Optional[str]   # set when all events are out_of_domain

    # --- Lease Enforcement ---
    # Bids auto-declined because the requested resource is already leased
    declined_bids: dict[str, str]       # resource_id -> reason string

    # --- Thread Continuity ---
    parent_thread_id: Optional[str]     # if set, agents inherit lease context from this thread

    # --- LangSmith run tracking ---
    current_run_id: Optional[str]   # populated by LangSmith tracer; used for feedback logging

    # --- Message History (LangGraph reducer) ---
    messages: Annotated[list[BaseMessage], add_messages]
