"""
Deprivation score and vulnerability index calculators.

Deprivation Score Formula (Blueprint v3):
    deprivation_score =
        min(days_since_last_grant / 30, 1.0) * 0.50
        + min(denial_streak / 10, 1.0) * 0.30
        + (denials_last_90d / max(grants + denials, 1)) * 0.20

    0.0–0.2  → Zone receiving resources regularly. No boost.
    0.2–0.5  → Zone starting to fall behind. Modest bid boost.
    0.5–0.8  → Zone consistently deprioritized. Significant boost.
    0.8–1.0  → Zone in severe deprivation. Near-automatic priority.

Vulnerability Index Formula (Blueprint v3):
    vulnerability_index =
        (disaster_frequency_per_year / 10) * 0.25
        + (infrastructure_age_years / 50) * 0.25
        + min(len(critical_facilities) / 5, 1.0) * 0.25
        + (1 - revenue_tier_score) * 0.25

    revenue_tier_score: low=0.2, medium=0.5, high=0.8

Composite Bid Score Formula (Blueprint v3, 4 weights):
    composite =
        urgency_score * 0.35
        + deprivation_score * 0.25
        + vulnerability_index * 0.25
        + precedent_score * 0.15

    urgency_score = blend of urgency_level factor and LLM priority_score.
    precedent_score passed in from bid_scoring_node (mediator LLM assessment).
"""
from config.scoring_weights import SCORING_WEIGHTS

REVENUE_TIER_SCORES: dict[str, float] = {
    "low": 0.2,
    "medium": 0.5,
    "high": 0.8,
}


def compute_deprivation_score(
    days_since_last_grant: float,
    denial_streak: int,
    denials_last_90d: int,
    grants_last_90d: int,
) -> float:
    """
    Compute the deprivation score for a city zone.

    Returns a float in [0.0, 1.0].
    Higher scores indicate historically deprived zones that deserve priority.
    """
    total_decisions = max(grants_last_90d + denials_last_90d, 1)

    recency_component = min(days_since_last_grant / 30.0, 1.0) * 0.50
    streak_component = min(denial_streak / 10.0, 1.0) * 0.30
    ratio_component = (denials_last_90d / total_decisions) * 0.20

    score = recency_component + streak_component + ratio_component
    return round(min(max(score, 0.0), 1.0), 4)


def compute_vulnerability_index(
    disaster_frequency_per_year: float,
    infrastructure_age_years: int,
    critical_facilities: list[str],
    revenue_tier: str,
) -> float:
    """
    Compute the vulnerability index for a city zone profile.

    Returns a float in [0.0, 1.0].
    Higher values mean the zone is more vulnerable and deserves structural priority.
    """
    revenue_tier_score = REVENUE_TIER_SCORES.get(revenue_tier, 0.5)

    disaster_component = min(disaster_frequency_per_year / 10.0, 1.0) * 0.25
    infra_component = min(infrastructure_age_years / 50.0, 1.0) * 0.25
    facilities_component = min(len(critical_facilities) / 5.0, 1.0) * 0.25
    equity_component = (1.0 - revenue_tier_score) * 0.25

    index = disaster_component + infra_component + facilities_component + equity_component
    return round(min(max(index, 0.0), 1.0), 4)


def deprivation_label(score: float) -> str:
    """Return a human-readable label for a deprivation score."""
    if score <= 0.2:
        return "none"
    elif score <= 0.5:
        return "modest"
    elif score <= 0.8:
        return "significant"
    else:
        return "severe"


def compute_composite_bid_score(
    priority_score: float,
    urgency_level: str,
    vulnerability_index: float,
    deprivation_score: float,
    precedent_score: float = 0.5,
) -> float:
    """
    Four-layer mediator scoring rubric (Blueprint v3):
        Urgency:       35% (SCORING_WEIGHTS['urgency'])
        Fairness:      25% (SCORING_WEIGHTS['fairness'])
        Vulnerability: 25% (SCORING_WEIGHTS['vulnerability'])
        Precedent:     15% (SCORING_WEIGHTS['precedent'])

    Args:
        priority_score: LLM-generated urgency score 0.0–1.0.
        urgency_level: 'routine' | 'elevated' | 'critical'.
        vulnerability_index: Zone structural vulnerability 0.0–1.0.
        deprivation_score: Zone historical deprivation 0.0–1.0.
        precedent_score: Mediator's assessment of precedent alignment 0.0–1.0
                         (defaults to 0.5 neutral when not explicitly provided).
    """
    urgency_weights: dict[str, float] = {
        "routine": 0.3,
        "elevated": 0.6,
        "critical": 1.0,
    }
    urgency_factor = urgency_weights.get(urgency_level, 0.5)
    # Blend urgency_level factor and LLM priority_score
    urgency_score = urgency_factor * 0.5 + priority_score * 0.5

    w = SCORING_WEIGHTS
    total = (
        urgency_score * w["urgency"]
        + deprivation_score * w["fairness"]
        + vulnerability_index * w["vulnerability"]
        + precedent_score * w["precedent"]
    )
    return round(min(max(total, 0.0), 1.0), 4)
