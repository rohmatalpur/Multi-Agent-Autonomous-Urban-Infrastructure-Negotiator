"""
RBAC guard functions used in domain subgraph rbac_check_node.

Validates that an agent's intended bid is within its permission scope
before allowing the agent to proceed to bid_formation_node.
"""
from dataclasses import dataclass
from typing import Optional

from rbac.policy import AgentPolicy, get_policy


@dataclass
class RBACResult:
    """Result of an RBAC permission check."""

    passed: bool
    agent_id: str
    permissions: list[str]      # granted resource types
    denial_reason: Optional[str] = None


def check_rbac_permission(
    agent_id: str,
    intended_resources: list[str],
    context: Optional[dict] = None,
) -> RBACResult:
    """
    Validate that agent_id is allowed to request the given resources.

    Args:
        agent_id: Domain agent identifier.
        intended_resources: Resources the agent plans to request.
        context: Optional context dict for conditional override checks
                 (e.g. {"incident_severity": "critical"}).

    Returns:
        RBACResult with passed=True if all resources are permitted.
    """
    context = context or {}

    try:
        policy = get_policy(agent_id)
    except KeyError:
        return RBACResult(
            passed=False,
            agent_id=agent_id,
            permissions=[],
            denial_reason=f"No RBAC policy registered for agent '{agent_id}'",
        )

    # Agent with "ALL" access (emergency) — always passes basic RBAC.
    # override_conditions only restrict commandeering OTHER agents' resources,
    # not the agent's own bidding rights.
    if "ALL" in policy.allowed_resources:
        return RBACResult(
            passed=True,
            agent_id=agent_id,
            permissions=list(intended_resources),
        )

    # Check each requested resource
    denied = [r for r in intended_resources if not policy.can_request_resource(r)]
    if denied:
        return RBACResult(
            passed=False,
            agent_id=agent_id,
            permissions=[r for r in intended_resources if r not in denied],
            denial_reason=(
                f"Agent '{agent_id}' is not permitted to request resources: {denied}. "
                f"Allowed: {list(policy.allowed_resources)}"
            ),
        )

    return RBACResult(
        passed=True,
        agent_id=agent_id,
        permissions=list(intended_resources),
    )


def clamp_priority_score(agent_id: str, priority_score: float) -> float:
    """
    Clamp priority_score to agent's maximum allowed value.
    Prevents agents from inflating scores beyond their policy ceiling.
    """
    try:
        policy = get_policy(agent_id)
        return min(priority_score, policy.max_priority_score)
    except KeyError:
        return min(priority_score, 0.5)  # safe default


def _check_conditions(conditions: dict, context: dict) -> bool:
    """Return True only if all required conditions are satisfied by context."""
    for key, required_value in conditions.items():
        # Support nested keys like "disaster_calendar.overall_risk_level"
        actual_value = _nested_get(context, key)
        if actual_value != required_value:
            return False
    return True


def _nested_get(data: dict, dotted_key: str) -> Optional[str]:
    """Traverse dot-notation key path in nested dict."""
    keys = dotted_key.split(".")
    current = data
    for k in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(k)
    return current
