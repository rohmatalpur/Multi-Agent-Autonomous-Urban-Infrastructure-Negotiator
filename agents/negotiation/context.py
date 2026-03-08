"""
Module-level negotiation context store.

Solves the problem of passing large AgentBid lists and active_leases to tools
without requiring the LLM to re-serialize them as tool parameters.

Populated once before the negotiation agent is invoked; read by tools via get_*().
"""
from typing import Any

_CONTEXT: dict[str, Any] = {
    "agent_bids": [],
    "active_leases": {},
    "conflict_map": {},
    "scored_bids": {},
    "resolution": None,
    "negotiation_round": 1,
    "equity_flags": [],
    "declined_bids": {},
    "negotiation_log": [],
}


def load_negotiation_context(
    agent_bids: list,
    active_leases: dict,
    negotiation_round: int = 1,
    declined_bids: dict | None = None,
) -> None:
    """Load negotiation context before invoking the negotiation agent."""
    _CONTEXT["agent_bids"] = list(agent_bids)
    _CONTEXT["active_leases"] = dict(active_leases)
    _CONTEXT["negotiation_round"] = negotiation_round
    _CONTEXT["declined_bids"] = dict(declined_bids or {})
    _CONTEXT["conflict_map"] = {}
    _CONTEXT["scored_bids"] = {}
    _CONTEXT["resolution"] = None
    _CONTEXT["equity_flags"] = []
    _CONTEXT["negotiation_log"] = []


def get_context() -> dict:
    return dict(_CONTEXT)


def update_context(**kwargs) -> None:
    _CONTEXT.update(kwargs)
