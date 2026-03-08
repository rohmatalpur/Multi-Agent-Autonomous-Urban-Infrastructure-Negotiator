"""
In-process lease registry — bridges OrchestratorState active_leases to
stateless tool functions (mediator_tools, conflict_detection).

The orchestrator loads active_leases into this registry before running each
negotiation cycle. Tools read from it without needing InjectedState.

Thread-safety: Python's GIL protects dict reads/writes for single-process use.
For multi-worker deployments, swap with a Redis-backed registry.
"""
from datetime import datetime, timezone
from typing import Optional

from state.models import ResourceLease, is_lease_expired

# Module-level registry: resource_id -> ResourceLease
_LEASE_REGISTRY: dict[str, ResourceLease] = {}


def load_registry(active_leases: dict[str, ResourceLease]) -> None:
    """
    Replace the current registry with leases from OrchestratorState.
    Called once at the start of each negotiation cycle.
    Automatically purges expired leases.
    """
    global _LEASE_REGISTRY
    _LEASE_REGISTRY = {
        rid: lease
        for rid, lease in active_leases.items()
        if not is_lease_expired(lease)
    }


def get_registry() -> dict[str, ResourceLease]:
    """Return a shallow copy of the current (non-expired) lease registry."""
    return {
        rid: lease
        for rid, lease in _LEASE_REGISTRY.items()
        if not is_lease_expired(lease)
    }


def check_resource(resource_id: str) -> Optional[ResourceLease]:
    """
    Return the active (non-expired) lease for resource_id, or None if available.
    """
    lease = _LEASE_REGISTRY.get(resource_id)
    if lease is None:
        return None
    if is_lease_expired(lease):
        # Lazily evict
        _LEASE_REGISTRY.pop(resource_id, None)
        return None
    return lease


def register_lease(lease: ResourceLease) -> None:
    """Add or replace a lease in the registry."""
    _LEASE_REGISTRY[lease["resource_id"]] = lease


def evict_expired() -> list[ResourceLease]:
    """Remove all expired leases; return the list of evicted leases."""
    expired = []
    for rid in list(_LEASE_REGISTRY.keys()):
        if is_lease_expired(_LEASE_REGISTRY[rid]):
            expired.append(_LEASE_REGISTRY.pop(rid))
    return expired


def clear_registry() -> None:
    """Reset the registry (used between test runs)."""
    _LEASE_REGISTRY.clear()
