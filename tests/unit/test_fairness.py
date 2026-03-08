"""
test_fairness.py — Unit tests for deprivation formula, vulnerability index,
composite scoring, and equity safety check (Blueprint v3).

Tests:
  - compute_deprivation_score with v3 weights (0.50/0.30/0.20)
  - compute_vulnerability_index with v3 formula (critical_facilities count)
  - compute_composite_bid_score with 4-weight system
  - deprivation_label thresholds
  - equity_flags raised by consensus_attempt_node for denial_streak >= 3
  - scoring_weights sum to 1.0
"""
import pytest

from memory.deprivation import (
    compute_composite_bid_score,
    compute_deprivation_score,
    compute_vulnerability_index,
    deprivation_label,
)


# ── Deprivation score (v3: 0.50/0.30/0.20) ───────────────────────────────────

class TestDeprivationScore:
    def test_zero_deprivation(self):
        """Zone receiving resources regularly should score near 0."""
        score = compute_deprivation_score(
            days_since_last_grant=0.0,
            denial_streak=0,
            denials_last_90d=0,
            grants_last_90d=10,
        )
        assert score == 0.0

    def test_maximum_deprivation(self):
        """Zone never granted resources should score close to 1.0."""
        score = compute_deprivation_score(
            days_since_last_grant=30.0,   # capped at 1.0 * 0.50 = 0.50
            denial_streak=10,              # capped at 1.0 * 0.30 = 0.30
            denials_last_90d=10,
            grants_last_90d=0,             # ratio = 1.0 * 0.20 = 0.20
        )
        assert score == 1.0

    def test_recency_weight_is_50pct(self):
        """Recency component alone (30+ days) should contribute 0.50."""
        score = compute_deprivation_score(
            days_since_last_grant=30.0,
            denial_streak=0,
            denials_last_90d=0,
            grants_last_90d=1,
        )
        assert score == pytest.approx(0.50, abs=0.001)

    def test_streak_weight_is_30pct(self):
        """Denial streak at max (10) alone should contribute 0.30."""
        score = compute_deprivation_score(
            days_since_last_grant=0.0,
            denial_streak=10,
            denials_last_90d=0,
            grants_last_90d=1,
        )
        assert score == pytest.approx(0.30, abs=0.001)

    def test_ratio_weight_is_20pct(self):
        """100% denial ratio alone should contribute 0.20."""
        score = compute_deprivation_score(
            days_since_last_grant=0.0,
            denial_streak=0,
            denials_last_90d=10,
            grants_last_90d=0,
        )
        assert score == pytest.approx(0.20, abs=0.001)

    def test_score_clamped_to_unit_interval(self):
        """Score must be in [0.0, 1.0]."""
        score = compute_deprivation_score(
            days_since_last_grant=999.0,
            denial_streak=999,
            denials_last_90d=999,
            grants_last_90d=0,
        )
        assert 0.0 <= score <= 1.0

    def test_partial_deprivation(self):
        """Moderate deprivation should produce score in [0.2, 0.5]."""
        score = compute_deprivation_score(
            days_since_last_grant=10.0,  # ~0.167 * 0.50 = 0.083
            denial_streak=2,             # 0.20 * 0.30 = 0.060
            denials_last_90d=3,
            grants_last_90d=7,           # ratio 0.30 * 0.20 = 0.060
        )
        assert 0.1 <= score <= 0.3

    def test_v3_weights_differ_from_v2(self):
        """Verify new weights (0.50/0.30/0.20) produce different result than old (0.40/0.35/0.25)."""
        # Pure streak scenario: only denial_streak matters
        streak_only = compute_deprivation_score(
            days_since_last_grant=0.0,
            denial_streak=5,
            denials_last_90d=0,
            grants_last_90d=1,
        )
        # v3: 0.50 * 0.30 = 0.150; v2 was: 0.50 * 0.35 = 0.175
        assert streak_only == pytest.approx(0.15, abs=0.001)


# ── Vulnerability index (v3: facility count instead of binary hospital) ───────

class TestVulnerabilityIndex:
    def test_zero_vulnerability(self):
        score = compute_vulnerability_index(
            disaster_frequency_per_year=0.0,
            infrastructure_age_years=0,
            critical_facilities=[],
            revenue_tier="high",
        )
        # equity component: (1 - 0.8) * 0.25 = 0.05
        assert score == pytest.approx(0.05, abs=0.001)

    def test_maximum_vulnerability(self):
        score = compute_vulnerability_index(
            disaster_frequency_per_year=10.0,   # 1.0 * 0.25 = 0.25
            infrastructure_age_years=50,         # 1.0 * 0.25 = 0.25
            critical_facilities=["A", "B", "C", "D", "E"],  # 5/5 * 0.25 = 0.25
            revenue_tier="low",                  # (1-0.2) * 0.25 = 0.20
        )
        assert score == pytest.approx(0.95, abs=0.01)

    def test_facility_count_not_binary(self):
        """More critical facilities → higher vulnerability (not binary like v2)."""
        score_1_facility = compute_vulnerability_index(
            disaster_frequency_per_year=5.0,
            infrastructure_age_years=25,
            critical_facilities=["Hospital A"],
            revenue_tier="medium",
        )
        score_5_facilities = compute_vulnerability_index(
            disaster_frequency_per_year=5.0,
            infrastructure_age_years=25,
            critical_facilities=["Hospital A", "Fire Station", "School", "Water Plant", "Shelter"],
            revenue_tier="medium",
        )
        assert score_5_facilities > score_1_facility

    def test_facilities_capped_at_5(self):
        """More than 5 facilities should not increase score beyond max."""
        score_5 = compute_vulnerability_index(
            disaster_frequency_per_year=0.0,
            infrastructure_age_years=0,
            critical_facilities=["A", "B", "C", "D", "E"],
            revenue_tier="high",
        )
        score_10 = compute_vulnerability_index(
            disaster_frequency_per_year=0.0,
            infrastructure_age_years=0,
            critical_facilities=["A", "B", "C", "D", "E", "F", "G", "H", "I", "J"],
            revenue_tier="high",
        )
        assert score_5 == score_10

    def test_revenue_tier_impact(self):
        """Low-revenue zones should have higher vulnerability than high-revenue."""
        base_args = dict(
            disaster_frequency_per_year=3.0,
            infrastructure_age_years=20,
            critical_facilities=["Hospital"],
        )
        low = compute_vulnerability_index(**base_args, revenue_tier="low")
        high = compute_vulnerability_index(**base_args, revenue_tier="high")
        assert low > high

    def test_score_clamped(self):
        score = compute_vulnerability_index(
            disaster_frequency_per_year=100.0,
            infrastructure_age_years=500,
            critical_facilities=["A"] * 100,
            revenue_tier="low",
        )
        assert 0.0 <= score <= 1.0


# ── Composite bid score (v3 4-weight) ────────────────────────────────────────

class TestCompositeBidScore:
    def test_scoring_weights_sum_to_one(self):
        from config.scoring_weights import SCORING_WEIGHTS
        total = sum(SCORING_WEIGHTS.values())
        assert total == pytest.approx(1.0, abs=1e-9)

    def test_critical_urgency_high_score(self):
        score = compute_composite_bid_score(
            priority_score=1.0,
            urgency_level="critical",
            vulnerability_index=0.8,
            deprivation_score=0.9,
            precedent_score=0.9,
        )
        assert score >= 0.85

    def test_routine_low_score(self):
        score = compute_composite_bid_score(
            priority_score=0.1,
            urgency_level="routine",
            vulnerability_index=0.1,
            deprivation_score=0.0,
            precedent_score=0.1,
        )
        assert score <= 0.30

    def test_precedent_contributes_15pct(self):
        """Varying only precedent_score should change composite by ~15%."""
        score_low = compute_composite_bid_score(
            priority_score=0.5,
            urgency_level="elevated",
            vulnerability_index=0.5,
            deprivation_score=0.5,
            precedent_score=0.0,
        )
        score_high = compute_composite_bid_score(
            priority_score=0.5,
            urgency_level="elevated",
            vulnerability_index=0.5,
            deprivation_score=0.5,
            precedent_score=1.0,
        )
        diff = score_high - score_low
        assert diff == pytest.approx(0.15, abs=0.01)

    def test_default_precedent_is_neutral(self):
        """precedent_score=0.5 (default) should give intermediate result."""
        score_default = compute_composite_bid_score(
            priority_score=0.5,
            urgency_level="elevated",
            vulnerability_index=0.5,
            deprivation_score=0.5,
        )
        assert 0.0 < score_default < 1.0

    def test_score_clamped(self):
        score = compute_composite_bid_score(
            priority_score=1.0,
            urgency_level="critical",
            vulnerability_index=1.0,
            deprivation_score=1.0,
            precedent_score=1.0,
        )
        assert 0.0 <= score <= 1.0


# ── Deprivation label thresholds ──────────────────────────────────────────────

class TestDeprivationLabel:
    @pytest.mark.parametrize("score,expected_label", [
        (0.0, "none"),
        (0.2, "none"),
        (0.21, "modest"),
        (0.5, "modest"),
        (0.51, "significant"),
        (0.8, "significant"),
        (0.81, "severe"),
        (1.0, "severe"),
    ])
    def test_label_thresholds(self, score: float, expected_label: str):
        assert deprivation_label(score) == expected_label


# ── Equity safety check in consensus_attempt_node ────────────────────────────

class TestEquitySafetyCheck:
    def _make_state(self, denial_streak: int, zone_denied: bool) -> dict:
        """Build a minimal NegotiationState for consensus testing."""
        return {
            "scored_bids": {
                "agent_a": {
                    "composite_score": 0.8,
                    "priority_score": 0.9,
                    "urgency_level": "critical",
                    "zone_vulnerability_index": 0.7,
                    "deprivation_score": 0.6,
                    "resources_requested": ["power_zone_1"],
                    "rank": 1,
                    "rationale": "",
                },
                "agent_b": {
                    "composite_score": 0.5,
                    "priority_score": 0.5,
                    "urgency_level": "elevated",
                    "zone_vulnerability_index": 0.4,
                    "deprivation_score": 0.8 if denial_streak >= 3 else 0.3,
                    "resources_requested": ["power_zone_1"],
                    "rank": 2,
                    "rationale": "",
                },
            },
            "conflict_map": {"power_zone_1": ["agent_a", "agent_b"]},
            "negotiation_round": 1,
            "negotiation_log": [],
            "active_leases": {},
            "agent_bids": [
                {
                    "agent_id": "agent_a",
                    "city_zone_id": "zone_alpha",
                    "denial_streak": 0,
                    "resources_requested": ["power_zone_1"],
                    "urgency_level": "critical",
                    "priority_score": 0.9,
                    "zone_vulnerability_index": 0.7,
                    "deprivation_score": 0.6,
                },
                {
                    "agent_id": "agent_b",
                    "city_zone_id": "zone_beta",
                    "denial_streak": denial_streak,
                    "resources_requested": ["power_zone_1"],
                    "urgency_level": "elevated",
                    "priority_score": 0.5,
                    "zone_vulnerability_index": 0.4,
                    "deprivation_score": 0.8 if denial_streak >= 3 else 0.3,
                },
            ],
            "escalation_required": False,
            "escalation_brief": None,
            "operator_decision": None,
            "resolution": None,
            "resolution_status": "pending",
            "equity_flags": [],
            "mediator_messages": [],
            "messages": [],
            "zones_granted_this_round": [],
            "zones_denied_this_round": [],
        }

    def test_equity_flag_raised_when_streak_gte_3(self):
        """Zone with denial_streak >= 3 that loses should trigger equity_flag."""
        from subgraphs.negotiation.nodes.consensus import consensus_attempt_node
        state = self._make_state(denial_streak=3, zone_denied=True)
        result = consensus_attempt_node(state)
        assert "zone_beta" in result["equity_flags"]

    def test_equity_flag_triggers_escalation(self):
        """equity_flags should force resolution_status = 'escalated'."""
        from subgraphs.negotiation.nodes.consensus import consensus_attempt_node
        state = self._make_state(denial_streak=3, zone_denied=True)
        result = consensus_attempt_node(state)
        assert result["resolution_status"] == "escalated"

    def test_no_equity_flag_below_threshold(self):
        """Zone with denial_streak < 3 that loses should NOT trigger equity_flag."""
        from subgraphs.negotiation.nodes.consensus import consensus_attempt_node
        state = self._make_state(denial_streak=2, zone_denied=True)
        result = consensus_attempt_node(state)
        assert "zone_beta" not in result.get("equity_flags", [])

    def test_equity_flag_not_raised_if_zone_granted(self):
        """A zone with high denial_streak that WINS should not get equity_flag."""
        from subgraphs.negotiation.nodes.consensus import consensus_attempt_node
        # Swap scores so agent_b wins
        state = self._make_state(denial_streak=5, zone_denied=False)
        # Swap scores
        state["scored_bids"]["agent_b"]["composite_score"] = 0.9
        state["scored_bids"]["agent_a"]["composite_score"] = 0.5
        result = consensus_attempt_node(state)
        # zone_beta won, so no equity flag
        assert "zone_beta" not in result.get("equity_flags", [])
