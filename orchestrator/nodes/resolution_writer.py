"""
resolution_writer_node — Encodes final lease assignments into OrchestratorState.

Runs after the negotiation subgraph completes (consensus or operator decision).
Finalizes active_leases, expired_leases, and sets resolution_status to 'resolved'.
"""
from datetime import datetime, timezone

from config.logging_config import get_logger
from memory.lease_registry import evict_expired, load_registry
from state.models import ResourceLease, is_lease_expired
from state.orchestrator_state import OrchestratorState

logger = get_logger(__name__)


def resolution_writer_node(state: OrchestratorState) -> dict:
    """
    Finalize resource lease assignments from the negotiation resolution.

    Moves expired leases to expired_leases list and writes new leases
    from the current resolution into active_leases.
    """
    resolution = state.get("resolution") or {}
    current_leases = dict(state.get("active_leases") or {})
    expired: list[ResourceLease] = list(state.get("expired_leases") or [])
    now = datetime.now(timezone.utc).isoformat()

    # Move expired leases out of active using proper timestamp comparison
    still_active: dict[str, ResourceLease] = {}
    for resource_id, lease in current_leases.items():
        if is_lease_expired(lease):
            expired.append(lease)
        else:
            still_active[resource_id] = lease

    # Sync the module-level registry with the now-pruned active leases
    # so that any subsequent same-process negotiation starts clean
    load_registry(still_active)

    # The allocation_writer_node already wrote leases into active_leases;
    # this node finalizes and logs the state
    final_leases = dict(state.get("active_leases") or still_active)

    log_entry = (
        f"Resolution finalized. Status: {state.get('resolution_status')}. "
        f"Active leases: {list(final_leases.keys())}. "
        f"Zones granted: {state.get('zones_granted_this_round', [])}. "
        f"Zones denied: {state.get('zones_denied_this_round', [])}."
    )

    logger.info(
        "Resolution written",
        status=state.get("resolution_status"),
        active_leases=list(final_leases.keys()),
        zones_granted=state.get("zones_granted_this_round"),
        zones_denied=state.get("zones_denied_this_round"),
    )

    return {
        "active_leases": final_leases,
        "expired_leases": expired,
        "resolution_status": state.get("resolution_status", "resolved"),
        "negotiation_log": [log_entry],
    }
