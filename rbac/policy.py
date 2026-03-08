"""
RBAC policy definitions for all domain agents.

Each agent has:
  - allowed_resources: resource types it can bid for
  - can_override: agents whose resources it can commandeer
  - max_priority_score: ceiling on priority_score in bids
  - override_conditions: conditions required for override rights
"""
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class AgentPolicy:
    """Immutable RBAC policy for a single domain agent."""

    agent_id: str
    allowed_resources: tuple[str, ...]
    can_override: tuple[str, ...]
    max_priority_score: float
    override_conditions: dict[str, Any]

    def can_request_resource(self, resource: str) -> bool:
        """Return True if agent is allowed to request this resource type."""
        return "ALL" in self.allowed_resources or resource in self.allowed_resources

    def can_override_agent(self, target_agent_id: str) -> bool:
        """Return True if agent has override rights over another agent."""
        return target_agent_id in self.can_override


# ──────────────────────────────────────────────────────────
# Agent Policy Registry
# ──────────────────────────────────────────────────────────

AGENT_POLICIES: dict[str, AgentPolicy] = {
    "power_grid": AgentPolicy(
        agent_id="power_grid",
        allowed_resources=("power_zones", "substations", "backup_feeds"),
        can_override=(),
        max_priority_score=0.75,
        override_conditions={},
    ),
    "traffic": AgentPolicy(
        agent_id="traffic",
        allowed_resources=("intersections", "signal_groups", "ramp_meters"),
        can_override=(),
        max_priority_score=0.70,
        override_conditions={},
    ),
    "emergency": AgentPolicy(
        agent_id="emergency",
        allowed_resources=("ALL",),
        can_override=("power_grid", "traffic"),
        max_priority_score=1.0,
        override_conditions={"incident_severity": "critical"},
    ),
    "events_mgmt": AgentPolicy(
        agent_id="events_mgmt",
        allowed_resources=("crowd_zones", "parking_feeds", "event_power"),
        can_override=(),
        max_priority_score=0.65,
        override_conditions={},
    ),
    "weather": AgentPolicy(
        agent_id="weather",
        allowed_resources=("drainage_pumps", "flood_barriers", "backup_routing"),
        can_override=("traffic",),
        max_priority_score=0.72,
        override_conditions={"disaster_calendar.overall_risk_level": "critical"},
    ),
}


def get_policy(agent_id: str) -> AgentPolicy:
    """Get RBAC policy for an agent. Raises KeyError if unknown."""
    if agent_id not in AGENT_POLICIES:
        raise KeyError(f"No RBAC policy registered for agent '{agent_id}'")
    return AGENT_POLICIES[agent_id]
