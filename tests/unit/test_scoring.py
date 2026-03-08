"""Unit tests for bid scoring and conflict detection logic."""
import pytest
from subgraphs.negotiation.nodes.conflict_detection import conflict_detection_node
from subgraphs.negotiation.nodes.consensus import consensus_attempt_node
from memory.deprivation import compute_composite_bid_score


def make_bid(agent_id, zone_id, resources, priority=0.5, urgency="elevated",
             vulnerability=0.5, deprivation=0.0, can_partial=True):
    return {
        "agent_id": agent_id,
        "city_zone_id": zone_id,
        "incident_id": "inc_001",
        "bid_round": 1,
        "resources_requested": resources,
        "duration_minutes": 60,
        "can_partial": can_partial,
        "fallback_resources": [],
        "estimated_impact": "impact",
        "priority_score": priority,
        "urgency_level": urgency,
        "justification": "test",
        "impact_if_denied": "bad",
        "supporting_ltm_refs": [],
        "last_resource_granted": "never",
        "days_since_last_grant": 10.0,
        "consecutive_denials": 0,
        "total_denials_last_90_days": 0,
        "total_grants_last_90_days": 1,
        "deprivation_score": deprivation,
        "zone_population": 50000,
        "zone_revenue_tier": "medium",
        "zone_revenue_annual_M": 100.0,
        "infrastructure_age_years": 20,
        "disaster_frequency_per_year": 1.0,
        "is_peak_disaster_month": False,
        "critical_facilities": [],
        "vulnerability_index": vulnerability,
    }


class TestConflictDetection:
    def test_detects_resource_overlap(self):
        state = {
            "agent_bids": [
                make_bid("power_grid", "zone_alpha", ["backup_feeds"]),
                make_bid("emergency", "zone_gamma", ["backup_feeds"]),
            ],
            "active_leases": {},
            "negotiation_round": 0,
        }
        result = conflict_detection_node(state)
        assert "backup_feeds" in result["conflict_map"]
        assert set(result["conflict_map"]["backup_feeds"]) == {"power_grid", "emergency"}

    def test_no_conflict_different_resources(self):
        state = {
            "agent_bids": [
                make_bid("power_grid", "zone_alpha", ["backup_feeds"]),
                make_bid("traffic", "zone_beta", ["signal_groups"]),
            ],
            "active_leases": {},
            "negotiation_round": 0,
        }
        result = conflict_detection_node(state)
        assert len(result["conflict_map"]) == 0

    def test_round_increments(self):
        state = {"agent_bids": [], "active_leases": {}, "negotiation_round": 2}
        result = conflict_detection_node(state)
        assert result["negotiation_round"] == 3


class TestCompositeScoring:
    def test_high_deprivation_can_outbid_low_deprivation(self):
        """Core equity test: high-deprivation zone should score higher."""
        score_deprived = compute_composite_bid_score(0.5, "elevated", 0.3, 0.85)
        score_wealthy = compute_composite_bid_score(0.6, "elevated", 0.3, 0.05)
        assert score_deprived > score_wealthy, (
            f"Deprived zone ({score_deprived:.3f}) should outbid wealthy zone ({score_wealthy:.3f})"
        )

    def test_critical_urgency_dominates(self):
        score = compute_composite_bid_score(1.0, "critical", 0.0, 0.0)
        assert score > 0.35  # 40% weight, full urgency

    def test_vulnerability_has_30_percent_weight(self):
        score_high_vuln = compute_composite_bid_score(0.5, "elevated", 1.0, 0.0)
        score_low_vuln = compute_composite_bid_score(0.5, "elevated", 0.0, 0.0)
        diff = score_high_vuln - score_low_vuln
        assert abs(diff - 0.30) < 0.05  # ~30% weight
