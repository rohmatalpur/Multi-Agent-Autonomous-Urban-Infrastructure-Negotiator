"""
Mediator scoring weights — Blueprint v3.

Four-layer composite bid score:
    urgency      35% — How urgent is the request (priority_score + urgency_level blend)
    fairness     25% — Deprivation history of the zone
    vulnerability 25% — Structural vulnerability of the zone
    precedent    15% — Alignment with human override precedents

These weights are used by memory.deprivation.compute_composite_bid_score()
and by the bid_scoring_node mediator.
"""

SCORING_WEIGHTS: dict[str, float] = {
    "urgency": 0.35,
    "fairness": 0.25,
    "vulnerability": 0.25,
    "precedent": 0.15,
}
