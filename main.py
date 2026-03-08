"""
AUIN — Adaptive Urban Infrastructure Negotiator
Entry point.

Usage:
    python main.py                          # Interactive simulation loop (default)
    python main.py --scenario storm         # Run a named scenario, then loop
    python main.py --event "custom text"    # Run a custom event, then loop
    python main.py --api                    # Start FastAPI server only
    python main.py --thread-id <id>         # Reuse thread for ongoing incident
"""
import argparse
import asyncio
import json
import sys
import uuid
from pathlib import Path

from config.logging_config import LOG_FILE, configure_logging, get_logger
from config.settings import settings

configure_logging()
logger = get_logger(__name__)

# ── Built-in named scenarios ───────────────────────────────────────────────────

SCENARIOS = {
    "storm": (
        "MULTI-INCIDENT ALERT — 14:35 UTC:\n"
        "1. Thunderstorm Category 3 hits Zone Alpha and Zone Beta. Flooding imminent in Zone Alpha.\n"
        "2. Stadium event (60,000 attendees) in Zone Delta requires crowd management and power.\n"
        "3. Major road accident on Highway 7 in Zone Beta — 3 vehicles, possible casualties.\n"
        "All systems respond immediately."
    ),
    "outage": (
        "Major power outage in Zone Alpha affecting 45,000 residents. "
        "Backup feeds needed immediately. Riverside General Hospital on backup generators."
    ),
    "coastal": (
        "Coastal storm surge warning for Zone Epsilon. "
        "Drainage pumps at 80% capacity. Flood barrier deployment needed."
    ),
    "accident": (
        "Multi-vehicle accident on Zone Beta interchange. "
        "Emergency services and traffic rerouting required urgently."
    ),
}

SCENARIO_HINTS = "\n".join(
    f"  {name:10s} — {text[:70]}..." for name, text in SCENARIOS.items()
)

# ── Display helpers ────────────────────────────────────────────────────────────

W = 70  # console width


def _sep(char="─"):
    print(char * W)


def _header(title: str):
    print("\n" + "═" * W)
    print(f"  {title}")
    print("═" * W)


def _section(title: str):
    print(f"\n  ┌─ {title} {'─' * (W - len(title) - 5)}┐")


def print_expressive_summary(result: dict, raw_event: str) -> None:
    """Print a detailed narrative summary of the negotiation outcome."""
    _header("AUIN  ·  NEGOTIATION COMPLETE")

    # ── What happened ──────────────────────────────────────────────────────────
    status = result.get("resolution_status", "unknown").upper()
    # operator_override means escalation was resolved by human — show as resolved
    operator_override = bool((result.get("resolution") or {}).get("operator_override"))
    escalated = result.get("escalation_required", False) and not operator_override
    status_icon = (
        "✔  RESOLVED (operator override)" if operator_override
        else "✖  ESCALATED" if escalated
        else ("✔  RESOLVED" if status == "RESOLVED" else f"●  {status}")
    )
    print(f"\n  Outcome:  {status_icon}")

    # ── Events parsed ──────────────────────────────────────────────────────────
    parsed_events = result.get("parsed_events", [])
    if parsed_events:
        _section("Events Detected")
        for ev in parsed_events:
            zone = ev.get("zone_id", "unknown zone")
            etype = ev.get("event_type", "unknown")
            severity = ev.get("severity", "?").upper()
            desc = ev.get("description", "")[:60]
            print(f"  │  [{severity:8s}]  {etype} @ {zone}")
            if desc:
                print(f"  │             {desc}")
        print(f"  └{'─' * (W - 3)}┘")

    # ── Agent bids ─────────────────────────────────────────────────────────────
    bids = result.get("agent_bids", [])
    scored = result.get("scored_bids", {})
    if bids:
        _section("Agent Requests & Scores")
        print(f"  │  {'Agent':<18} {'Urgency':<12} {'Score':>6}  {'Resources Requested'}")
        print(f"  │  {'─'*18} {'─'*12} {'─'*6}  {'─'*25}")
        for bid in sorted(bids, key=lambda b: scored.get(b["agent_id"], {}).get("composite_score", 0), reverse=True):
            aid = bid.get("agent_id", "?")
            urgency = bid.get("urgency_level", "?")
            resources = ", ".join(bid.get("resources_requested", []))
            score_val = scored.get(aid, {}).get("composite_score", 0.0)
            print(f"  │  {aid:<18} {urgency:<12} {score_val:>6.3f}  {resources}")
        print(f"  └{'─' * (W - 3)}┘")

    # ── Rationales ─────────────────────────────────────────────────────────────
    rationales = {aid: s.get("rationale", "") for aid, s in scored.items() if s.get("rationale")}
    if rationales:
        _section("Mediator Rationales")
        for aid, rationale in rationales.items():
            print(f"  │  {aid}: {rationale[:W - 10]}")
        print(f"  └{'─' * (W - 3)}┘")

    # ── Allocation decisions ───────────────────────────────────────────────────
    resolution = result.get("resolution") or {}
    allocations = resolution.get("allocations", {})
    zones_granted = result.get("zones_granted_this_round", [])
    zones_denied = result.get("zones_denied_this_round", [])

    _section("Allocation Decisions")
    if allocations:
        print(f"  │  GRANTED:")
        for resource, agent in allocations.items():
            zone = next((b["city_zone_id"] for b in bids if b["agent_id"] == agent), "?")
            print(f"  │    ✔  {resource:<30} → {agent} (zone: {zone})")
    unresolved = resolution.get("unresolved", {})
    if unresolved:
        print(f"  │  UNRESOLVED (sent to compromise/escalation):")
        for resource, agents in unresolved.items():
            print(f"  │    ⚡  {resource:<30} ← contested by: {', '.join(agents)}")
    if zones_denied:
        print(f"  │  DENIED zones: {', '.join(zones_denied)}")

    declined_bids = result.get("declined_bids", {})
    if declined_bids:
        print(f"  │  AUTO-DECLINED (resource already leased):")
        for resource, reason in declined_bids.items():
            print(f"  │    ⛔  {resource:<30} — {reason}")

    equity_flags = resolution.get("equity_flags", [])
    if equity_flags:
        print(f"  │  ⚠  EQUITY FLAGS (ORD-2021-017): {', '.join(equity_flags)}")
    print(f"  └{'─' * (W - 3)}┘")

    # ── Active leases ──────────────────────────────────────────────────────────
    active_leases = result.get("active_leases", {})
    if active_leases:
        _section("Active Leases")
        for resource, lease in active_leases.items():
            holder = lease.get("holder_agent", "?")
            duration = lease.get("duration_minutes", "?")
            print(f"  │  {resource:<30}  holder={holder}  duration={duration}min")
        print(f"  └{'─' * (W - 3)}┘")

    # ── Escalation ────────────────────────────────────────────────────────────
    if escalated:
        brief = str(result.get("escalation_brief", ""))
        _section("Escalation Brief")
        for line in brief.split("\n")[:8]:
            print(f"  │  {line[:W - 6]}")
        print(f"  └{'─' * (W - 3)}┘")

    # ── Negotiation log ───────────────────────────────────────────────────────
    neg_log = result.get("negotiation_log", [])
    if neg_log:
        _section("Negotiation Log")
        for entry in neg_log[-6:]:  # last 6 entries to avoid flood
            print(f"  │  {str(entry)[:W - 6]}")
        print(f"  └{'─' * (W - 3)}┘")

    print("\n" + "═" * W + "\n")


# ── Core negotiation runner ────────────────────────────────────────────────────

async def run_negotiation(raw_event: str, thread_id: str | None = None) -> dict:
    """
    Run a full negotiation cycle.
    If the graph hits a human-escalation interrupt, prints the conflict brief
    and asks for your decision directly in this terminal, then resumes the graph.
    """
    from langgraph.types import Command
    from orchestrator.graph import build_orchestrator

    thread_id = thread_id or str(uuid.uuid4())
    orchestrator = build_orchestrator()
    config = {
        "configurable": {"thread_id": thread_id},
        "recursion_limit": 150,
    }

    initial_state = {
        "raw_event_input": raw_event,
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
        "declined_bids": {},
        "equity_flags": [],
        "zones_granted_this_round": [],
        "zones_denied_this_round": [],
        "escalation_required": False,
        "escalation_brief": None,
        "operator_decision": None,
        "current_run_id": None,
        "parent_thread_id": thread_id,
        "resolution": None,
        "resolution_status": "pending",
        "out_of_domain_response": None,
        "messages": [],
    }

    logger.info("Negotiation starting", thread_id=thread_id)
    result = await orchestrator.ainvoke(initial_state, config=config)

    # ── Check for human escalation interrupt ──────────────────────────────
    snapshot = await orchestrator.aget_state(config)
    pending = [
        iv
        for task in (snapshot.tasks or [])
        for iv in (getattr(task, "interrupts", None) or [])
    ]

    if pending:
        interrupt_value = getattr(pending[0], "value", {}) or {}

        # Enrich payload with scored bids and agent bids from current state
        current_values = snapshot.values or {}
        interrupt_value.setdefault("scored_bids",  current_values.get("scored_bids", {}))
        interrupt_value.setdefault("agent_bids",   current_values.get("agent_bids", []))
        interrupt_value.setdefault("equity_flags", current_values.get("equity_flags", []))

        logger.warning("Human escalation interrupt detected", thread_id=thread_id)

        # ── Print escalation brief inline ──────────────────────────────
        print(f"\n  {'═' * 68}")
        print("  ⚡  HUMAN DECISION REQUIRED — automated resolution failed.")
        print(f"  {'─' * 68}")

        brief = interrupt_value.get("escalation_brief", "")
        if brief:
            print("\n  ESCALATION BRIEF:")
            for line in str(brief).splitlines():
                print(f"    {line}")

        deadlocked = interrupt_value.get("deadlocked_resources", {})
        if deadlocked:
            print("\n  DEADLOCKED RESOURCES:")
            for resource, agents in deadlocked.items():
                print(f"    {resource}  ←  contested by: {', '.join(agents)}")

        scored = interrupt_value.get("scored_bids", {})
        if scored:
            print("\n  BID SCORES:")
            for agent, score_data in scored.items():
                score = score_data.get("composite_score", 0.0) if isinstance(score_data, dict) else score_data
                print(f"    {agent:<20} score={score:.3f}")

        print(f"\n  {'─' * 68}")
        print("  Enter your allocation decision below.")
        print("  Example: 'Grant backup_feed_5 to emergency. Deny power_grid.'")
        print(f"  {'─' * 68}")

        try:
            decision = input("\n  Your decision: ").strip()
        except (EOFError, KeyboardInterrupt):
            decision = "No decision provided — apply best-effort resolution."

        if not decision:
            decision = "No decision provided — apply best-effort resolution."

        logger.info("Operator decision received", thread_id=thread_id)
        print(f"\n  ✔  Decision recorded. Resuming negotiation...\n")
        result = await orchestrator.ainvoke(Command(resume=decision), config=config)

    logger.info(
        "Negotiation complete",
        thread_id=thread_id,
        status=result.get("resolution_status") if isinstance(result, dict) else "unknown",
    )
    return dict(result) if isinstance(result, dict) else {}


# ── Interactive simulation loop ────────────────────────────────────────────────

async def run_interactive(first_event: str | None = None, thread_id: str | None = None) -> None:
    """
    Interactive simulation loop.
    Runs scenarios one at a time, prints an expressive summary after each,
    then asks whether to run another or quit.
    """
    print("\n" + "═" * W)
    print("  AUIN — Adaptive Urban Infrastructure Negotiator")
    print("  Interactive Simulation Mode")
    print("═" * W)
    print(f"\n  Logs → {LOG_FILE.resolve()}")
    print(f"\n  Built-in scenarios you can type:\n{SCENARIO_HINTS}")
    print("\n  Type a scenario name OR paste any custom event description.")
    print("  Type 'quit' or 'exit' to stop.\n")

    round_num = 0

    while True:
        round_num += 1

        # ── Get event input ────────────────────────────────────────────────
        if first_event and round_num == 1:
            raw_event = first_event
            # Expand named scenario shorthand
            raw_event = SCENARIOS.get(raw_event, raw_event)
            print(f"\n  Running scenario: {raw_event[:80]}...")
        else:
            try:
                user_input = input(f"\n  [{round_num}] Enter scenario (or 'quit'): ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\n\n  Goodbye.\n")
                break

            if not user_input or user_input.lower() in ("quit", "exit", "q"):
                print("\n  Goodbye.\n")
                break

            raw_event = SCENARIOS.get(user_input, user_input)

        # ── Run negotiation ────────────────────────────────────────────────
        print(f"\n  Processing... (this may take a few seconds)\n")
        _sep()
        try:
            result = await run_negotiation(raw_event, thread_id=thread_id)
        except Exception as exc:
            print(f"\n  ✖  Negotiation failed: {exc}\n")
            logger.exception("Negotiation failed", error=str(exc))
            continue

        # ── Out-of-domain short-circuit ───────────────────────────────────
        if result.get("out_of_domain_response"):
            print("\n  ── Out of Domain ──")
            for line in result["out_of_domain_response"].splitlines():
                print(f"  {line}")
            print()
            continue

        # ── Show expressive summary ────────────────────────────────────────
        print_expressive_summary(result, raw_event)

        # ── Ask for next action ────────────────────────────────────────────
        try:
            choice = input("  Run another scenario? [Y/n]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\n\n  Goodbye.\n")
            break

        if choice in ("n", "no", "q", "quit", "exit"):
            print("\n  Goodbye.\n")
            break
        # else loop continues


# ── API server ─────────────────────────────────────────────────────────────────

def run_api() -> None:
    """Start FastAPI server."""
    import uvicorn
    print(f"\n  Starting AUIN API on http://{settings.api_host}:{settings.api_port}\n")
    uvicorn.run(
        "api.app:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=settings.app_env == "development",
        log_level=settings.log_level.lower(),
    )


# ── Entry point ────────────────────────────────────────────────────────────────

async def main() -> None:
    parser = argparse.ArgumentParser(
        description="AUIN — Adaptive Urban Infrastructure Negotiator"
    )
    parser.add_argument(
        "--scenario", choices=list(SCENARIOS.keys()), default=None,
        help="Named scenario to run first (then enters interactive loop)"
    )
    parser.add_argument(
        "--event", type=str,
        help="Custom raw event text to run first (then enters interactive loop)"
    )
    parser.add_argument(
        "--api", action="store_true",
        help="Start FastAPI server only (no interactive loop)"
    )
    parser.add_argument(
        "--thread-id", type=str,
        help="Thread ID for STM continuity across scenarios"
    )
    args = parser.parse_args()

    if args.api:
        run_api()
        return

    first_event = args.event or (SCENARIOS[args.scenario] if args.scenario else None)
    await run_interactive(first_event=first_event, thread_id=args.thread_id)


if __name__ == "__main__":
    asyncio.run(main())
