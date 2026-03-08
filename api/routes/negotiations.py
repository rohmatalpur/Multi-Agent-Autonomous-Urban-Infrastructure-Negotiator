"""
GET /negotiations/{thread_id} — Retrieve negotiation state and result.
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Any, Optional

from api.routes.events import _active_negotiations
from config.logging_config import get_logger

router = APIRouter()
logger = get_logger(__name__)


class NegotiationStatusResponse(BaseModel):
    thread_id: str
    status: str
    resolution_status: Optional[str] = None
    zones_granted: list[str] = []
    zones_denied: list[str] = []
    escalation_required: bool = False
    escalation_brief: Optional[str] = None
    active_leases: dict = {}
    negotiation_log: list[str] = []
    scored_bids: dict = {}


@router.get("/{thread_id}", response_model=NegotiationStatusResponse)
async def get_negotiation_status(thread_id: str):
    """
    Get the current state of a negotiation by thread_id.

    Status values:
      processing   — negotiation in progress
      resolved     — consensus reached, leases allocated
      escalated    — deadlock, awaiting operator decision
      failed       — system error
    """
    record = _active_negotiations.get(thread_id)
    if not record:
        raise HTTPException(status_code=404, detail=f"Negotiation {thread_id} not found")

    result = record.get("result", {})
    return NegotiationStatusResponse(
        thread_id=thread_id,
        status=record.get("status", "processing"),
        resolution_status=result.get("resolution_status"),
        zones_granted=result.get("zones_granted_this_round", []),
        zones_denied=result.get("zones_denied_this_round", []),
        escalation_required=result.get("escalation_required", False),
        escalation_brief=result.get("escalation_brief"),
        active_leases=result.get("active_leases", {}),
        negotiation_log=result.get("negotiation_log", []),
        scored_bids=result.get("scored_bids", {}),
    )


@router.get("/", response_model=list[dict])
async def list_negotiations():
    """List all active/recent negotiations (last 100)."""
    return [
        {"thread_id": tid, "status": rec.get("status"), "has_result": "result" in rec}
        for tid, rec in list(_active_negotiations.items())[-100:]
    ]
