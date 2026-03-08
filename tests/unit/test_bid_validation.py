"""Unit tests for bid validation logic."""
import pytest
from subgraphs.domain.nodes.bid_validation import _validate_bid


def make_valid_bid(**overrides) -> dict:
    """Return a valid AgentBid dict with optional overrides."""
    bid = {
        "agent_id": "power_grid",
        "city_zone_id": "zone_alpha",
        "incident_id": "inc_001",
        "bid_round": 1,
        "resources_requested": ["backup_feeds"],
        "duration_minutes": 120,
        "can_partial": True,
        "fallback_resources": ["substations"],
        "estimated_impact": "Critical restoration",
        "priority_score": 0.72,
        "urgency_level": "critical",
        "justification": "Hospital at risk",
        "impact_if_denied": "Power loss in 4h",
        "supporting_ltm_refs": [],
        "last_resource_granted": "backup_feeds",
        "days_since_last_grant": 25.0,
        "consecutive_denials": 3,
        "total_denials_last_90_days": 5,
        "total_grants_last_90_days": 1,
        "deprivation_score": 0.62,
        "zone_population": 85000,
        "zone_revenue_tier": "low",
        "zone_revenue_annual_M": 42.5,
        "infrastructure_age_years": 38,
        "disaster_frequency_per_year": 4.2,
        "is_peak_disaster_month": True,
        "critical_facilities": ["Hospital"],
        "vulnerability_index": 0.67,
    }
    bid.update(overrides)
    return bid


class TestBidValidation:
    def test_valid_bid_passes(self):
        bid = make_valid_bid()
        errors = _validate_bid(bid, "power_grid")
        assert errors == []

    def test_missing_required_field(self):
        bid = make_valid_bid()
        del bid["agent_id"]
        errors = _validate_bid(bid, "power_grid")
        assert any("agent_id" in e for e in errors)

    def test_priority_score_out_of_range(self):
        bid = make_valid_bid(priority_score=1.5)
        errors = _validate_bid(bid, "power_grid")
        assert any("priority_score" in e for e in errors)

    def test_priority_score_exceeds_rbac_ceiling(self):
        bid = make_valid_bid(priority_score=0.9)  # ceiling is 0.75
        errors = _validate_bid(bid, "power_grid")
        assert any("ceiling" in e for e in errors)

    def test_invalid_urgency_level(self):
        bid = make_valid_bid(urgency_level="extreme")
        errors = _validate_bid(bid, "power_grid")
        assert any("urgency_level" in e for e in errors)

    def test_empty_resources_requested(self):
        bid = make_valid_bid(resources_requested=[])
        errors = _validate_bid(bid, "power_grid")
        assert any("resources_requested" in e for e in errors)

    def test_duration_out_of_range(self):
        bid = make_valid_bid(duration_minutes=5)  # minimum is 15
        errors = _validate_bid(bid, "power_grid")
        assert any("duration_minutes" in e for e in errors)

    def test_deprivation_score_out_of_range(self):
        bid = make_valid_bid(deprivation_score=1.5)
        errors = _validate_bid(bid, "power_grid")
        assert any("deprivation_score" in e for e in errors)

    def test_emergency_priority_score_1_is_valid(self):
        bid = make_valid_bid(agent_id="emergency", priority_score=1.0)
        errors = _validate_bid(bid, "emergency")
        assert not any("ceiling" in e for e in errors)
