"""
Checkpointer configuration for the AUIN system.

Two kinds of checkpointers:
  1. Orchestrator checkpointer  — one shared MemorySaver for the top-level graph,
                                  keyed by thread_id (one per negotiation run).
  2. Per-agent checkpointers    — one MemorySaver per domain/negotiation/ltm agent,
                                  keyed by namespaced thread "{parent_thread_id}_{agent_id}"
                                  so agent message histories never bleed across agents
                                  or across negotiation runs.

Production upgrade path: swap MemorySaver for PostgresSaver or RedisSaver
to persist state across process restarts.
"""
from functools import lru_cache

from langgraph.checkpoint.memory import MemorySaver


# ── Orchestrator checkpointer ─────────────────────────────────────────────────

@lru_cache(maxsize=1)
def get_memory_checkpointer() -> MemorySaver:
    """
    Return the single shared MemorySaver for the orchestrator graph.
    Persists OrchestratorState across interrupt → resume cycles within the same thread_id.
    """
    return MemorySaver()


# ── Per-agent checkpointers ───────────────────────────────────────────────────

# One MemorySaver per agent — isolated checkpointers
_AGENT_SAVERS: dict[str, MemorySaver] = {}


def get_agent_checkpointer(agent_id: str) -> MemorySaver:
    """
    Return the MemorySaver for a specific agent.
    Created on first call; cached for the process lifetime.
    """
    if agent_id not in _AGENT_SAVERS:
        _AGENT_SAVERS[agent_id] = MemorySaver()
    return _AGENT_SAVERS[agent_id]


def make_agent_thread_id(parent_thread_id: str, agent_id: str) -> str:
    """
    Construct the namespaced thread ID for an agent's checkpointer.

    Example:
        make_agent_thread_id("run-abc123", "power_grid")
        -> "run-abc123_power_grid"
    """
    return f"{parent_thread_id}_{agent_id}"


def make_agent_config(parent_thread_id: str, agent_id: str) -> dict:
    """
    Build the LangGraph config dict for an agent invocation.
    Passes the namespaced thread_id to the agent's isolated checkpointer.
    """
    return {
        "configurable": {
            "thread_id": make_agent_thread_id(parent_thread_id, agent_id),
        },
        "recursion_limit": 50,
    }
