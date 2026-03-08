"""
Run AUIN evaluations using the LangSmith evaluate() SDK.

When LANGCHAIN_TRACING_V2=true, scenarios are synced to a LangSmith dataset
and evaluate() is used so every run, score, and rationale appears in the
LangSmith Experiments dashboard.

When tracing is disabled (or --local is passed), falls back to a local runner
that prints results to stdout without touching LangSmith.

Usage:
    python evals/run_evals.py                       # LangSmith if tracing on, else local
    python evals/run_evals.py --scenario S001       # Single scenario
    python evals/run_evals.py --local               # Force local runner
    python evals/run_evals.py --dataset-name myds   # Use a named LangSmith dataset
"""
import argparse
import asyncio
import json
import os
import uuid
from pathlib import Path
from typing import Optional

from config.logging_config import configure_logging, get_logger
from evals.evaluators import ALL_EVALUATORS

configure_logging()
logger = get_logger(__name__)

SCENARIOS_PATH = Path(__file__).parent / "scenarios.json"
DEFAULT_DATASET_NAME = "auin-negotiation-scenarios"
EXPERIMENT_PREFIX = "mediator-fairness"

# ── Shared initial state template ─────────────────────────────────────────────

_DEFAULT_INITIAL_STATE: dict = {
    "parsed_events": [],
    "affected_agents": [],
    "affected_zones": [],
    "agent_bids": [],
    "agent_scratchpads": {},
    "negotiation_round": 0,
    "conflict_map": {},
    "scored_bids": {},
    "negotiation_log": [],
    "active_leases": {},
    "expired_leases": [],
    "zones_granted_this_round": [],
    "zones_denied_this_round": [],
    "escalation_required": False,
    "escalation_brief": None,
    "operator_decision": None,
    "current_run_id": None,
    "resolution": None,
    "resolution_status": "pending",
    "messages": [],
}


# ── Data loading ───────────────────────────────────────────────────────────────

def load_scenarios() -> list[dict]:
    with open(SCENARIOS_PATH) as f:
        return json.load(f)


# ── LangSmith dataset sync ─────────────────────────────────────────────────────

def sync_dataset_to_langsmith(
    scenarios: list[dict],
    dataset_name: str,
) -> Optional[str]:
    """
    Create or update a LangSmith dataset from scenarios.json.

    Only uploads examples that are not already present (matched by scenario_id
    in example metadata). Returns the dataset name on success, None on failure.
    """
    try:
        from langsmith import Client
        client = Client()

        # Create dataset if it doesn't exist
        if client.has_dataset(dataset_name=dataset_name):
            dataset = client.read_dataset(dataset_name=dataset_name)
            logger.info("Found existing LangSmith dataset", dataset_id=str(dataset.id))
        else:
            dataset = client.create_dataset(
                dataset_name=dataset_name,
                description=(
                    "AUIN negotiation evaluation scenarios — "
                    "fairness correctness and deprivation-aware allocation"
                ),
            )
            logger.info("Created LangSmith dataset", dataset_id=str(dataset.id))

        # Diff: only upload scenarios not already in the dataset
        existing = list(client.list_examples(dataset_id=dataset.id))
        existing_scenario_ids = {
            ex.metadata.get("scenario_id")
            for ex in existing
            if ex.metadata
        }
        new_scenarios = [
            s for s in scenarios
            if s["scenario_id"] not in existing_scenario_ids
        ]

        if new_scenarios:
            client.create_examples(
                inputs=[
                    {"raw_event_input": s["raw_event_input"]}
                    for s in new_scenarios
                ],
                outputs=[
                    {
                        "expected_winner": s.get("expected_winner", {}),
                        "expected_fairness_outcome": s.get("expected_fairness_outcome", ""),
                        "expected_escalation": (
                            s.get("expected_fairness_outcome") == "escalated"
                        ),
                    }
                    for s in new_scenarios
                ],
                metadata=[
                    {"scenario_id": s["scenario_id"], "name": s["name"]}
                    for s in new_scenarios
                ],
                dataset_id=dataset.id,
            )
            logger.info(
                "Synced new scenarios to LangSmith",
                count=len(new_scenarios),
                skipped=len(existing_scenario_ids),
            )
        else:
            logger.info(
                "All scenarios already in LangSmith dataset",
                count=len(existing_scenario_ids),
            )

        return dataset_name

    except Exception as e:
        logger.warning("LangSmith dataset sync failed — will fall back to local runner", error=str(e))
        return None


# ── Evaluation target ──────────────────────────────────────────────────────────

async def _invoke_orchestrator(raw_event_input: str) -> dict:
    """Run one negotiation and return the full final state."""
    from orchestrator.graph import build_orchestrator
    orchestrator = build_orchestrator()
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    initial_state = {**_DEFAULT_INITIAL_STATE, "raw_event_input": raw_event_input}
    result = await orchestrator.ainvoke(initial_state, config=config)
    return dict(result)


def negotiation_target(inputs: dict) -> dict:
    """
    Synchronous target function consumed by langsmith.evaluation.evaluate().

    LangSmith calls this once per example with inputs={'raw_event_input': '...'}.
    Returns the orchestrator's final state dict as outputs.
    """
    return asyncio.run(_invoke_orchestrator(inputs["raw_event_input"]))


# ── LangSmith evaluate() runner ────────────────────────────────────────────────

def run_langsmith_evaluate(
    scenarios: list[dict],
    dataset_name: str,
    filter_scenario_id: Optional[str] = None,
) -> None:
    """
    Sync scenarios to LangSmith and run evaluate() SDK.

    Results — per-example scores, rationales, and traces — appear in the
    LangSmith Experiments dashboard under the experiment prefix.
    """
    from langsmith import Client
    from langsmith.evaluation import evaluate

    # Sync scenarios → dataset
    synced_name = sync_dataset_to_langsmith(scenarios, dataset_name)
    if not synced_name:
        logger.error("Dataset sync failed — aborting LangSmith evaluate()")
        return

    # Optionally filter to a specific scenario
    data: object = synced_name
    if filter_scenario_id:
        client = Client()
        all_examples = list(client.list_examples(dataset_name=synced_name))
        filtered = [
            ex for ex in all_examples
            if ex.metadata and ex.metadata.get("scenario_id") == filter_scenario_id
        ]
        if not filtered:
            logger.error("Scenario not found in dataset", scenario_id=filter_scenario_id)
            return
        data = iter(filtered)

    experiment_label = (
        f"{EXPERIMENT_PREFIX}-{filter_scenario_id}"
        if filter_scenario_id
        else EXPERIMENT_PREFIX
    )

    logger.info(
        "Starting LangSmith evaluate()",
        dataset=synced_name,
        experiment=experiment_label,
    )

    results = evaluate(
        negotiation_target,
        data=data,
        evaluators=ALL_EVALUATORS,
        experiment_prefix=experiment_label,
        max_concurrency=1,      # sequential: avoids DB connection races
        metadata={
            "system": "AUIN",
            "version": "v2.0",
            "description": "Fairness-aware urban infrastructure negotiation",
        },
    )

    # Print a compact summary from the returned ExperimentResults
    print(f"\n{'='*60}")
    print(f"LangSmith Experiment: {experiment_label}")
    print(f"Dataset: {synced_name}")
    try:
        for res in results:
            feedback_list = res.get("feedback", []) or []
            scores = {f.key: f.score for f in feedback_list}
            raw_input = res.get("inputs", {}).get("raw_event_input", "")[:55]
            print(f"\n  [{raw_input}...]")
            for k, v in scores.items():
                score_str = f"{v:.2f}" if v is not None else "N/A"
                print(f"    {k}: {score_str}")
    except Exception:
        print("  (Results logged to LangSmith — check the Experiments dashboard)")
    print(f"{'='*60}\n")


# ── Local runner (fallback / --local) ─────────────────────────────────────────

async def run_single_local(scenario: dict) -> dict:
    """Run one scenario locally and evaluate with mock Run/Example objects."""
    thread_id = str(uuid.uuid4())
    logger.info("Running scenario locally", scenario_id=scenario["scenario_id"])

    result = await _invoke_orchestrator(scenario["raw_event_input"])

    class _Run:
        outputs = result

    class _Example:
        outputs = scenario

    run_obj, example_obj = _Run(), _Example()
    eval_results = {
        ev(run_obj, example_obj)["key"]: ev(run_obj, example_obj)
        for ev in ALL_EVALUATORS
    }

    return {
        "scenario_id": scenario["scenario_id"],
        "name": scenario["name"],
        "thread_id": thread_id,
        "resolution_status": result.get("resolution_status"),
        "zones_granted": result.get("zones_granted_this_round"),
        "zones_denied": result.get("zones_denied_this_round"),
        "escalated": result.get("escalation_required"),
        "evaluations": eval_results,
        "overall_score": (
            sum(e["score"] for e in eval_results.values()) / len(eval_results)
        ),
    }


async def run_all_local(
    scenarios: list[dict],
    filter_scenario_id: Optional[str] = None,
) -> None:
    """Run all (or one) evaluation scenarios locally and print results."""
    if filter_scenario_id:
        scenarios = [s for s in scenarios if s["scenario_id"] == filter_scenario_id]

    if not scenarios:
        logger.error("No matching scenarios found", scenario_id=filter_scenario_id)
        return

    results = []
    for scenario in scenarios:
        result = await run_single_local(scenario)
        results.append(result)

        print(f"\n{'='*60}")
        print(f"Scenario: {result['scenario_id']} — {result['name']}")
        print(f"Status:        {result['resolution_status']}")
        print(f"Zones Granted: {result['zones_granted']}")
        print(f"Zones Denied:  {result['zones_denied']}")
        print(f"Overall Score: {result['overall_score']:.2f}")
        for key, eval_r in result["evaluations"].items():
            print(f"  {key}: {eval_r['score']:.2f} — {eval_r['comment']}")

    overall = sum(r["overall_score"] for r in results) / len(results)
    print(f"\n{'='*60}")
    print(f"OVERALL EVAL SCORE: {overall:.2f}  ({len(results)} scenarios)")


# ── Entry point ────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(description="Run AUIN evaluations")
    parser.add_argument("--scenario", type=str, help="Run specific scenario by ID")
    parser.add_argument(
        "--local",
        action="store_true",
        help="Force local evaluation — skips LangSmith evaluate() SDK",
    )
    parser.add_argument(
        "--dataset-name",
        type=str,
        default=DEFAULT_DATASET_NAME,
        help=f"LangSmith dataset name (default: {DEFAULT_DATASET_NAME})",
    )
    args = parser.parse_args()

    scenarios = load_scenarios()
    langsmith_enabled = (
        os.environ.get("LANGCHAIN_TRACING_V2", "").lower() == "true"
        and not args.local
    )

    if langsmith_enabled:
        try:
            run_langsmith_evaluate(
                scenarios,
                dataset_name=args.dataset_name,
                filter_scenario_id=args.scenario,
            )
        except ImportError as e:
            logger.warning(
                "langsmith.evaluation not available — falling back to local runner",
                error=str(e),
            )
            asyncio.run(run_all_local(scenarios, filter_scenario_id=args.scenario))
    else:
        asyncio.run(run_all_local(scenarios, filter_scenario_id=args.scenario))


if __name__ == "__main__":
    main()
