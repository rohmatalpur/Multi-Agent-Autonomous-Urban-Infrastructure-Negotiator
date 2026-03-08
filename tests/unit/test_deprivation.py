"""Unit tests for deprivation score and vulnerability index calculators (v3)."""
import pytest
from memory.deprivation import (
    compute_deprivation_score,
    compute_vulnerability_index,
    compute_composite_bid_score,
    deprivation_label,
)


class TestDeprivationScore:
    def test_zero_deprivation_for_recently_served_zone(self):
        score = compute_deprivation_score(
            days_since_last_grant=0.0,
            denial_streak=0,
            denials_last_90d=0,
            grants_last_90d=10,
        )
        assert score < 0.1

    def test_high_deprivation_for_chronically_denied_zone(self):
        score = compute_deprivation_score(
            days_since_last_grant=30.0,   # 30+ days → capped at 1.0 * 0.50
            denial_streak=10,              # max streak → 1.0 * 0.30
            denials_last_90d=9,
            grants_last_90d=1,
        )
        assert score > 0.8, f"Expected >0.8, got {score}"

    def test_score_clamped_to_0_1(self):
        score = compute_deprivation_score(999.0, 999, 999, 0)
        assert 0.0 <= score <= 1.0

    def test_formula_components_v3(self):
        # Controlled: only recency matters (30 days = 1.0 * 0.50 = 0.50)
        score = compute_deprivation_score(
            days_since_last_grant=30.0,
            denial_streak=0,
            denials_last_90d=0,
            grants_last_90d=10,
        )
        assert abs(score - 0.50) < 0.01  # 0.50 recency weight in v3

    def test_deprivation_label(self):
        assert deprivation_label(0.1) == "none"
        assert deprivation_label(0.35) == "modest"
        assert deprivation_label(0.65) == "significant"
        assert deprivation_label(0.9) == "severe"


class TestVulnerabilityIndex:
    def test_high_vulnerability_for_risky_low_revenue_zone(self):
        idx = compute_vulnerability_index(
            disaster_frequency_per_year=8.0,
            infrastructure_age_years=45,
            critical_facilities=["Hospital A", "Hospital B", "Fire HQ", "School", "Shelter"],
            revenue_tier="low",
        )
        assert idx > 0.7

    def test_low_vulnerability_for_new_high_revenue_zone(self):
        idx = compute_vulnerability_index(
            disaster_frequency_per_year=0.5,
            infrastructure_age_years=5,
            critical_facilities=[],
            revenue_tier="high",
        )
        assert idx < 0.2

    def test_index_clamped_to_0_1(self):
        idx = compute_vulnerability_index(100, 1000, ["A"] * 100, "low")
        assert 0.0 <= idx <= 1.0

    def test_more_facilities_means_higher_vulnerability(self):
        # v3: facility count (not binary hospital check)
        idx_few = compute_vulnerability_index(4.0, 30, ["Hospital A"], "low")
        idx_many = compute_vulnerability_index(4.0, 30, ["A", "B", "C", "D", "E"], "low")
        assert idx_many > idx_few


class TestCompositeBidScore:
    def test_critical_urgency_high_vulnerability_high_deprivation(self):
        score = compute_composite_bid_score(1.0, "critical", 0.9, 0.9, precedent_score=0.9)
        assert score > 0.85

    def test_routine_urgency_low_vulnerability_low_deprivation(self):
        score = compute_composite_bid_score(0.2, "routine", 0.1, 0.05, precedent_score=0.1)
        assert score < 0.2

    def test_score_clamped_to_0_1(self):
        score = compute_composite_bid_score(2.0, "critical", 2.0, 2.0, precedent_score=2.0)
        assert score <= 1.0

    def test_deprivation_and_vulnerability_equal_weight(self):
        # v3: both are 25%. Zone A: high deprivation, low vulnerability.
        score_a = compute_composite_bid_score(0.5, "elevated", 0.1, 0.9, precedent_score=0.5)
        # Zone B: low deprivation, high vulnerability.
        score_b = compute_composite_bid_score(0.5, "elevated", 0.9, 0.1, precedent_score=0.5)
        # Should be approximately equal (both 25%)
        assert abs(score_a - score_b) < 0.05

    def test_precedent_score_default_neutral(self):
        # precedent_score defaults to 0.5 (neutral)
        score_default = compute_composite_bid_score(0.5, "elevated", 0.5, 0.5)
        score_explicit = compute_composite_bid_score(0.5, "elevated", 0.5, 0.5, precedent_score=0.5)
        assert abs(score_default - score_explicit) < 1e-6
