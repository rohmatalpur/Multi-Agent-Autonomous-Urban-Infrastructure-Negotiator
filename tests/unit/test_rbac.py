"""Unit tests for RBAC policy and guard functions."""
import pytest
from rbac.guards import check_rbac_permission, clamp_priority_score
from rbac.policy import get_policy, AGENT_POLICIES


class TestAgentPolicies:
    def test_all_five_agents_have_policies(self):
        expected = {"power_grid", "traffic", "emergency", "events_mgmt", "weather"}
        assert set(AGENT_POLICIES.keys()) == expected

    def test_emergency_has_all_resource_access(self):
        policy = get_policy("emergency")
        assert "ALL" in policy.allowed_resources

    def test_emergency_max_priority_score_is_1(self):
        policy = get_policy("emergency")
        assert policy.max_priority_score == 1.0

    def test_power_grid_max_priority_score(self):
        policy = get_policy("power_grid")
        assert policy.max_priority_score == 0.75

    def test_events_mgmt_lowest_priority_ceiling(self):
        policy = get_policy("events_mgmt")
        assert policy.max_priority_score == 0.65

    def test_weather_can_override_traffic(self):
        policy = get_policy("weather")
        assert policy.can_override_agent("traffic")

    def test_power_grid_cannot_override_anyone(self):
        policy = get_policy("power_grid")
        assert not policy.can_override_agent("traffic")
        assert not policy.can_override_agent("emergency")

    def test_unknown_agent_raises_key_error(self):
        with pytest.raises(KeyError):
            get_policy("unknown_agent")


class TestRBACGuards:
    def test_power_grid_allowed_resources(self):
        result = check_rbac_permission("power_grid", ["backup_feeds"])
        assert result.passed

    def test_power_grid_denied_for_wrong_resource(self):
        result = check_rbac_permission("power_grid", ["crowd_zones"])
        assert not result.passed
        assert "crowd_zones" in result.denial_reason

    def test_emergency_passes_for_any_resource(self):
        result = check_rbac_permission(
            "emergency",
            ["intersections", "backup_feeds", "crowd_zones"],
            context={"incident_severity": "critical"},
        )
        assert result.passed

    def test_emergency_fails_without_critical_condition(self):
        result = check_rbac_permission(
            "emergency",
            ["intersections"],
            context={"incident_severity": "medium"},
        )
        assert not result.passed

    def test_weather_can_request_drainage_pumps(self):
        result = check_rbac_permission("weather", ["drainage_pumps"])
        assert result.passed

    def test_unknown_agent_fails(self):
        result = check_rbac_permission("mystery_agent", ["backup_feeds"])
        assert not result.passed


class TestPriorityScoreClamping:
    def test_clamp_exceeds_ceiling(self):
        clamped = clamp_priority_score("events_mgmt", 0.9)
        assert clamped == 0.65

    def test_no_clamp_within_ceiling(self):
        clamped = clamp_priority_score("emergency", 0.95)
        assert clamped == 0.95

    def test_emergency_allows_up_to_1(self):
        clamped = clamp_priority_score("emergency", 1.0)
        assert clamped == 1.0

    def test_unknown_agent_uses_safe_default(self):
        clamped = clamp_priority_score("unknown", 0.9)
        assert clamped == 0.5
