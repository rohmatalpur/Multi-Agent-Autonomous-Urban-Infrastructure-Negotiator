"""
POST /events/submit — Submit a city event to trigger a negotiation cycle.
"""
import uuid
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel, Field

from config.logging_config import get_logger

router = APIRouter()
logger = get_logger(__name__)

# In-memory store of active negotiations (keyed by thread_id)
# Production: replace with Redis or PostgreSQL
_active_negotiations: dict[str, dict] = {}


class EventSubmitRequest(BaseModel):
    raw_event_input: str = Field(..., min_length=10, description="Free-text city alert description")
    thread_id: Optional[str] = Field(None, description="Reuse existing thread for ongoing incident")


class EventSubmitResponse(BaseModel):
    thread_id: str
    status: str
    message: str


@router.post("/submit", response_model=EventSubmitResponse)
async def submit_event(request: EventSubmitRequest, background_tasks: BackgroundTasks):
    """
    Submit a city event for autonomous negotiation.

    Returns immediately with a thread_id. Poll GET /negotiations/{thread_id}
    for status updates. If the negotiation requires human input, the status
    will be 'escalated' and a POST to /operator/decision is required.
    """
    thread_id = request.thread_id or str(uuid.uuid4())

    logger.info("Event submitted", thread_id=thread_id, input_length=len(request.raw_event_input))

    _active_negotiations[thread_id] = {
        "thread_id": thread_id,
        "status": "processing",
        "raw_event_input": request.raw_event_input,
    }

    background_tasks.add_task(_run_negotiation_background, thread_id, request.raw_event_input)

    return EventSubmitResponse(
        thread_id=thread_id,
        status="processing",
        message=f"Negotiation started. Poll GET /negotiations/{thread_id} for status.",
    )


async def _run_negotiation_background(thread_id: str, raw_event: str) -> None:
    """Run the full negotiation cycle in the background."""
    try:
        from orchestrator.graph import build_orchestrator

        orchestrator = build_orchestrator()
        config = {"configurable": {"thread_id": thread_id}}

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
            "zones_granted_this_round": [],
            "zones_denied_this_round": [],
            "escalation_required": False,
            "escalation_brief": None,
            "operator_decision": None,
            "resolution": None,
            "resolution_status": "pending",
            "messages": [],
        }

        result = await orchestrator.ainvoke(initial_state, config=config)
        _active_negotiations[thread_id].update({
            "status": result.get("resolution_status", "completed"),
            "result": result,
        })
    except Exception as e:
        logger.error("Background negotiation failed", thread_id=thread_id, error=str(e))
        _active_negotiations[thread_id]["status"] = "failed"
        _active_negotiations[thread_id]["error"] = str(e)
