"""
lease_registry_loader_node — Loads active_leases into the module-level lease registry
before the domain agent fan-out begins.

This node runs after conflict_detector and before the Send() fan-out, ensuring that:
1. Domain agents can call check_active_leases() and see accurate lease state.
2. Mediator tools (get_resource_availability) reflect currently occupied resources.
3. Expired leases are purged from state before any new bids are assessed.

Placement in graph: conflict_detector → lease_loader → [Send() fan-out]
"""
from config.logging_config import get_logger
from memory.lease_registry import load_registry
from state.models import ResourceLease, is_lease_expired
from state.orchestrator_state import OrchestratorState

logger = get_logger(__name__)


def lease_registry_loader_node(state: OrchestratorState) -> dict:
    """
    Sync OrchestratorState.active_leases into the module-level lease registry.
    Purge expired leases from state so downstream nodes see a clean picture.
    """
    current_leases: dict[str, ResourceLease] = dict(state.get("active_leases") or {})
    expired: list[ResourceLease] = list(state.get("expired_leases") or [])

    still_active: dict[str, ResourceLease] = {}
    newly_expired: list[ResourceLease] = []

    for resource_id, lease in current_leases.items():
        if is_lease_expired(lease):
            newly_expired.append(lease)
            logger.info(
                "Lease expired — removed from active",
                resource_id=resource_id,
                holder=lease.get("holder_agent"),
                expires_at=lease.get("expires_at"),
            )
        else:
            still_active[resource_id] = lease

    # Load fresh (non-expired) leases into the module-level registry
    load_registry(still_active)

    if newly_expired:
        logger.info(
            "Lease registry loaded",
            active_count=len(still_active),
            expired_count=len(newly_expired),
            active_resources=list(still_active.keys()),
        )
        print(f"\n  ── Lease Registry ──")
        print(f"  Active leases: {list(still_active.keys()) or 'none'}")
        if newly_expired:
            print(f"  Expired (cleared): {[l['resource_id'] for l in newly_expired]}")
        print()

    return {
        "active_leases": still_active,
        "expired_leases": expired + newly_expired,
    }
