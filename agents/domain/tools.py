"""
Domain agent tool factories.

Each factory function returns a @tool with agent_id / zone_id baked in via closure,
so the LLM never has to pass identity parameters.

Tool execution order enforced by the system prompt:
  1. retrieve_zone_memory       — load LTM context
  2. <sensor tools>             — call domain sensor/API tools (from AGENT_TOOLS)
  3. check_rbac_permissions     — validate what resources are requestable
  4. check_active_leases        — avoid bidding for already-occupied resources
  5. submit_bid                 — form, validate, and finalise the bid

Tools 1, 3, 4, 5 are created here as closures per agent.
Sensor tools (2) come from tools/registry.AGENT_TOOLS and are appended at agent creation time.
"""
import json
import uuid
from datetime import datetime
from typing import Any

from langchain_core.tools import tool

from config.logging_config import get_logger
from config.zone_agent_map import AGENT_ALLOWED_RESOURCES, AGENT_RESOURCE_IDS
from memory.lease_registry import get_registry
from memory.ltm_store import LTMStore
from rbac.guards import check_rbac_permission, clamp_priority_score
from state.models import ResourceLease

logger = get_logger(__name__)


# ── 1. retrieve_zone_memory ────────────────────────────────────────────────────

def make_retrieve_zone_memory(agent_id: str, zone_id: str):
    """Factory: create a retrieve_zone_memory tool for this agent/zone."""

    @tool
    def retrieve_zone_memory(include_human_overrides: bool = False) -> dict:
        """
        Retrieve Long-Term Memory context for this zone:
        - zone profile (demographics, vulnerability)
        - resource history (deprivation score, denial streak)
        - disaster calendar for current month
        - top-5 semantically similar past negotiation outcomes
        - past human override decisions (emergency agent only)

        Call this as your FIRST action before anything else.

        Args:
            include_human_overrides: Set True for emergency agent to retrieve
                                     past operator override decisions.
        Returns:
            Dict with zone_profile, zone_history, disaster_calendar,
            past_outcomes, human_overrides (list).
        """
        ltm = LTMStore()
        current_month = datetime.now().month

        zone_profile = ltm.get_zone_profile(zone_id)
        zone_history = ltm.get_zone_history(zone_id)
        disaster_calendar = ltm.get_disaster_calendar(zone_id, current_month)

        scenario_text = f"Zone {zone_id}: agent {agent_id}"
        past_outcomes = ltm.retrieve_past_outcomes(scenario_text, k=5, zone_id=zone_id)

        human_overrides: list[dict] = []
        if include_human_overrides or agent_id == "emergency":
            human_overrides = ltm.get_human_overrides(scenario_text, k=3, zone_id=zone_id)

        logger.info(
            "LTM memory retrieved",
            agent_id=agent_id,
            zone_id=zone_id,
            deprivation_score=zone_history.get("deprivation_score", 0.0),
        )

        return {
            "zone_profile": zone_profile,
            "zone_history": zone_history,
            "disaster_calendar": disaster_calendar,
            "past_outcomes": past_outcomes,
            "human_overrides": human_overrides,
            "deprivation_score": zone_history.get("deprivation_score", 0.0),
        }

    retrieve_zone_memory.__name__ = f"retrieve_zone_memory_{agent_id}"
    return retrieve_zone_memory


# ── 2. check_rbac_permissions ─────────────────────────────────────────────────

def make_check_rbac_permissions(agent_id: str, zone_id: str):
    """Factory: create a check_rbac_permissions tool for this agent."""

    @tool
    def check_rbac_permissions(incident_severity: str = "medium") -> dict:
        """
        Validate RBAC permissions for this agent given the current incident severity.
        Returns the list of resource types this agent is authorised to request.

        Call this AFTER sensor analysis and BEFORE submit_bid.

        Args:
            incident_severity: Severity of the current incident —
                               'low' | 'medium' | 'high' | 'critical'.
        Returns:
            Dict with status ('PASS'|'FAIL'), permissions (list[str]),
            denial_reason (str or None), available_resource_ids (list[str]).
        """
        from rbac.policy import get_policy

        intended_resources = AGENT_ALLOWED_RESOURCES.get(agent_id, [])
        context: dict[str, Any] = {"incident_severity": incident_severity}

        result = check_rbac_permission(
            agent_id=agent_id,
            intended_resources=intended_resources,
            context=context,
        )

        # Override audit for emergency/weather agents
        if result.passed:
            policy = get_policy(agent_id)
            if policy.can_override:
                override_active = any(
                    context.get(cond_key) == cond_val
                    for cond_key, cond_val in policy.override_conditions.items()
                )
                if override_active:
                    logger.warning(
                        "Agent override rights exercised",
                        agent_id=agent_id,
                        override_targets=list(policy.can_override),
                    )

        logger.info(
            "RBAC check result",
            agent_id=agent_id,
            passed=result.passed,
            permissions=result.permissions,
        )

        return {
            "status": "PASS" if result.passed else "FAIL",
            "permissions": result.permissions,
            "denial_reason": result.denial_reason,
            "available_resource_ids": AGENT_RESOURCE_IDS.get(agent_id, []),
        }

    check_rbac_permissions.__name__ = f"check_rbac_permissions_{agent_id}"
    return check_rbac_permissions


# ── 3. check_active_leases ────────────────────────────────────────────────────

def make_check_active_leases(agent_id: str):
    """Factory: create a check_active_leases tool for this agent."""

    @tool
    def check_active_leases() -> dict:
        """
        Check which resources in this agent's resource pool are currently
        occupied by active leases (either this agent's own or other agents').

        Call this BEFORE submit_bid to avoid requesting already-occupied resources.
        Resources marked 'occupied_by_other' should be omitted from your bid or
        replaced with fallback_resources.

        Returns:
            Dict with:
              - available: list of resource_ids free to request
              - occupied_by_self: resources held by this agent (renewable)
              - occupied_by_other: resources held by other agents (do NOT request)
              - lease_details: {resource_id: {holder, expires_at}}
        """
        registry = get_registry()
        own_resources = AGENT_RESOURCE_IDS.get(agent_id, [])

        available: list[str] = []
        occupied_by_self: list[str] = []
        occupied_by_other: list[str] = []
        lease_details: dict[str, dict] = {}

        for resource_id in own_resources:
            lease: ResourceLease | None = registry.get(resource_id)
            if lease is None:
                available.append(resource_id)
            elif lease["holder_agent"] == agent_id:
                occupied_by_self.append(resource_id)
                lease_details[resource_id] = {
                    "holder": lease["holder_agent"],
                    "expires_at": lease.get("expires_at", "unknown"),
                }
            else:
                occupied_by_other.append(resource_id)
                lease_details[resource_id] = {
                    "holder": lease["holder_agent"],
                    "expires_at": lease.get("expires_at", "unknown"),
                }

        logger.info(
            "Lease check",
            agent_id=agent_id,
            available_count=len(available),
            occupied_by_other_count=len(occupied_by_other),
        )

        return {
            "available": available,
            "occupied_by_self": occupied_by_self,
            "occupied_by_other": occupied_by_other,
            "lease_details": lease_details,
        }

    check_active_leases.__name__ = f"check_active_leases_{agent_id}"
    return check_active_leases


# ── 4. submit_bid ─────────────────────────────────────────────────────────────

def make_submit_bid(agent_id: str, zone_id: str):
    """Factory: create a submit_bid tool that runs bid formation + validation."""

    @tool
    def submit_bid(
        resources_requested: list[str],
        duration_minutes: int,
        can_partial: bool,
        fallback_resources: list[str],
        priority_score: float,
        urgency_level: str,
        justification: str,
        impact_if_denied: str,
        situation_summary: str,
        live_data_summary: str,
        incident_id: str = "",
    ) -> dict:
        """
        Finalise and submit this agent's resource bid for the current incident.

        Performs RBAC score clamping and bid validation.
        Call this as your LAST action after all analysis is complete.

        Args:
            resources_requested: List of specific resource IDs to request.
            duration_minutes: How long resources are needed (15-480 min).
            can_partial: True if partial allocation is acceptable.
            fallback_resources: Alternative resources if primary denied.
            priority_score: Urgency 0.0 (routine) to 1.0 (life-threatening).
            urgency_level: 'routine' | 'elevated' | 'critical'.
            justification: Why this agent deserves the resources.
            impact_if_denied: Consequences if denied.
            situation_summary: Brief description of the current situation.
            live_data_summary: Summary of sensor/tool readings.
            incident_id: Event ID (generated if not provided).

        Returns:
            Dict with bid_accepted (bool) and the full AgentBid, or
            error details if validation fails.
        """
        from memory.ltm_store import LTMStore

        # Clamp priority score to RBAC policy ceiling
        clamped_score = clamp_priority_score(agent_id, priority_score)

        # Validate urgency_level
        allowed_urgency = {"routine", "elevated", "critical"}
        if urgency_level not in allowed_urgency:
            urgency_level = "elevated"

        if not incident_id:
            incident_id = str(uuid.uuid4())

        # Pull LTM context for fairness layers
        ltm = LTMStore()
        zone_profile = ltm.get_zone_profile(zone_id)
        zone_history = ltm.get_zone_history(zone_id)
        disaster_calendar = ltm.get_disaster_calendar(zone_id, datetime.now().month)

        is_peak = (
            disaster_calendar.get("is_peak_flood_month", False)
            or disaster_calendar.get("is_peak_storm_month", False)
            or disaster_calendar.get("is_peak_heatwave_month", False)
        )

        denial_streak = zone_history.get("denial_streak", 0)
        total_denials_last_90d = zone_history.get("total_denials_last_90d", 0)
        total_grants_last_90d = zone_history.get("total_grants_last_90d", 0)
        last_granted_ts = zone_history.get("last_granted_ts", "never")

        bid = {
            # Layer 1: Identity
            "agent_id": agent_id,
            "city_zone_id": zone_id,
            "incident_id": incident_id,
            "bid_round": 1,

            # Layer 2: Request
            "resources_requested": resources_requested,
            "duration_minutes": max(15, min(480, duration_minutes)),
            "can_partial": can_partial,
            "fallback_resources": fallback_resources,
            "live_data_summary": live_data_summary,

            # Layer 3: Urgency
            "priority_score": clamped_score,
            "urgency_level": urgency_level,
            "justification": justification,
            "impact_if_denied": impact_if_denied,

            # Layer 4: Fairness Context
            "last_granted_ts": last_granted_ts,
            "days_since_last_grant": float(zone_history.get("days_since_last_grant", 30.0)),
            "denial_streak": int(denial_streak),
            "total_denials_last_90d": int(total_denials_last_90d),
            "total_grants_last_90d": int(total_grants_last_90d),
            "deprivation_score": float(zone_history.get("deprivation_score", 0.0)),

            # Layer 5: City Profile Context
            "zone_population": int(zone_profile.get("population", 0)),
            "zone_revenue_tier": zone_profile.get("revenue_tier", "medium"),
            "zone_revenue_annual_m": float(zone_profile.get("revenue_annual_m", 0.0)),
            "infrastructure_age_years": int(zone_profile.get("infrastructure_age_years", 0)),
            "disaster_frequency_per_year": float(zone_profile.get("disaster_frequency_per_year", 0.0)),
            "disaster_types": list(zone_profile.get("disaster_types", [])),
            "peak_disaster_months": list(zone_profile.get("peak_disaster_months", [])),
            "is_peak_disaster_month": is_peak,
            "critical_facilities": list(zone_profile.get("critical_facilities", [])),
            "zone_vulnerability_index": float(zone_profile.get("vulnerability_index", 0.0)),
        }

        # Basic validation
        available_ids = AGENT_RESOURCE_IDS.get(agent_id, [])
        invalid_resources = [r for r in resources_requested if r and r not in available_ids]
        if invalid_resources:
            logger.warning(
                "Bid references unknown resource IDs",
                agent_id=agent_id,
                invalid=invalid_resources,
            )

        logger.info(
            "Bid submitted",
            agent_id=agent_id,
            urgency=urgency_level,
            priority_score=clamped_score,
            resources=resources_requested,
        )

        return {
            "bid_accepted": True,
            "bid": bid,
            "situation_summary": situation_summary,
        }

    submit_bid.__name__ = f"submit_bid_{agent_id}"
    return submit_bid


# ── Tool set builder ──────────────────────────────────────────────────────────

def build_domain_agent_tools(agent_id: str, zone_id: str) -> list:
    """
    Build the complete tool list for a domain agent's create_react_agent.

    Returns:
        [retrieve_zone_memory, check_rbac_permissions, check_active_leases,
         submit_bid, ...sensor_tools_for_agent]
    """
    from tools.registry import AGENT_TOOLS as SENSOR_TOOLS

    orchestration_tools = [
        make_retrieve_zone_memory(agent_id, zone_id),
        make_check_rbac_permissions(agent_id, zone_id),
        make_check_active_leases(agent_id),
        make_submit_bid(agent_id, zone_id),
    ]
    sensor_tools = SENSOR_TOOLS.get(agent_id, [])
    return orchestration_tools + sensor_tools
