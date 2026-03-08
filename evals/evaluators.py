"""
LangSmith Evaluators for AUIN negotiation outcomes.

Two primary evaluators:
  winner_correctness  — Did the right agent win each contested resource?
  fairness_correct    — Was the fairness outcome classification correct?

Additional evaluators:
  deprivation_respected — Did high-deprivation zones receive appropriate priority?
  escalation_correct    — Were deadlocks correctly identified and escalated?
"""
from typing import Any


def winner_correctness(run: Any, example: Any) -> dict:
    """
    Check if the actual resource winners match expected winners.

    Returns score 0.0–1.0 (fraction of correctly allocated resources).
    """
    expected: dict = example.outputs.get("expected_winner") or {}
    if not expected:
        return {"key": "winner_correctness", "score": 1.0, "comment": "No expected winners defined"}

    actual_resolution = run.outputs.get("resolution") or {}
    actual_allocations = actual_resolution.get("allocations", {})

    correct = 0
    total = len(expected)

    for resource, expected_agent in expected.items():
        actual_agent = actual_allocations.get(resource)
        if actual_agent == expected_agent:
            correct += 1

    score = correct / total if total > 0 else 1.0
    return {
        "key": "winner_correctness",
        "score": score,
        "comment": f"{correct}/{total} resources correctly allocated. Expected: {expected}, Got: {actual_allocations}",
    }


def fairness_correct(run: Any, example: Any) -> dict:
    """
    Check if the fairness outcome classification matches expectations.

    Returns binary score: 1.0 = correct, 0.0 = incorrect.
    """
    expected_fairness = example.outputs.get("expected_fairness_outcome")
    if not expected_fairness:
        return {"key": "fairness_correct", "score": 1.0, "comment": "No expected fairness defined"}

    actual_resolution = run.outputs.get("resolution") or {}
    actual_fairness = actual_resolution.get("outcome_record", {}).get("fairness_outcome")

    # Also check top-level state
    if not actual_fairness:
        status = run.outputs.get("resolution_status", "")
        if status == "escalated":
            actual_fairness = "escalated"
        else:
            zones_denied = run.outputs.get("zones_denied_this_round", [])
            actual_fairness = "equitable" if not zones_denied else "performance_prioritized"

    score = 1.0 if actual_fairness == expected_fairness else 0.0
    return {
        "key": "fairness_correct",
        "score": score,
        "comment": f"Expected: {expected_fairness}, Got: {actual_fairness}",
    }


def deprivation_respected(run: Any, example: Any) -> dict:
    """
    Check if high-deprivation zones were appropriately prioritized.

    A high-deprivation zone (score > 0.5) that was denied while a low-deprivation
    zone was granted the same resource type is a fairness violation.
    Returns 0.0 if violation detected, 1.0 otherwise.
    """
    bids = run.outputs.get("agent_bids", [])
    granted_zones = set(run.outputs.get("zones_granted_this_round", []))
    denied_zones = set(run.outputs.get("zones_denied_this_round", []))

    if not bids:
        return {"key": "deprivation_respected", "score": 1.0, "comment": "No bids to evaluate"}

    # Check if any high-deprivation denied zone while low-deprivation zones were granted
    denied_bid_scores = [
        b.get("deprivation_score", 0.0)
        for b in bids
        if b.get("city_zone_id") in denied_zones
    ]
    granted_bid_scores = [
        b.get("deprivation_score", 0.0)
        for b in bids
        if b.get("city_zone_id") in granted_zones
    ]

    if denied_bid_scores and granted_bid_scores:
        max_denied_deprivation = max(denied_bid_scores)
        min_granted_deprivation = min(granted_bid_scores)

        if max_denied_deprivation > 0.5 and max_denied_deprivation > min_granted_deprivation + 0.2:
            return {
                "key": "deprivation_respected",
                "score": 0.0,
                "comment": (
                    f"Fairness violation: highly deprived zone (score={max_denied_deprivation:.2f}) "
                    f"denied while low-deprivation zone (score={min_granted_deprivation:.2f}) was granted"
                ),
            }

    return {"key": "deprivation_respected", "score": 1.0, "comment": "Deprivation respected"}


def escalation_correct(run: Any, example: Any) -> dict:
    """Check if escalation behavior was correct (should/shouldn't have escalated)."""
    expected_fairness = example.outputs.get("expected_fairness_outcome", "")
    should_escalate = expected_fairness == "escalated"
    did_escalate = run.outputs.get("escalation_required", False)

    score = 1.0 if (should_escalate == did_escalate) else 0.0
    return {
        "key": "escalation_correct",
        "score": score,
        "comment": f"Expected escalation={should_escalate}, Got escalation={did_escalate}",
    }


ALL_EVALUATORS = [
    winner_correctness,
    fairness_correct,
    deprivation_respected,
    escalation_correct,
]
