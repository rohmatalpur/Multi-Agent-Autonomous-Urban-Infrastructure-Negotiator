"""
POST /operator/decision — Submit human operator decision for escalated negotiation.
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from langgraph.types import Command

from api.routes.events import _active_negotiations
from config.logging_config import get_logger

router = APIRouter()
logger = get_logger(__name__)


class OperatorDecisionRequest(BaseModel):
    thread_id: str = Field(..., description="Thread ID of the escalated negotiation")
    decision: str = Field(
        ...,
        min_length=10,
        description=(
            "Operator resource allocation decision. "
            "Example: 'Grant backup_feeds to emergency agent. Deny events_mgmt. "
            "Rationale: life-safety priority over entertainment event.'"
        ),
    )


class OperatorDecisionResponse(BaseModel):
    thread_id: str
    status: str
    message: str


@router.post("/decision", response_model=OperatorDecisionResponse)
async def submit_operator_decision(request: OperatorDecisionRequest):
    """
    Submit operator decision to resume an escalated (interrupted) negotiation.

    The decision string is passed to apply_operator_decision_node which
    parses and applies the allocation. The result is stored in LTM as a
    HumanOverrideDecision for future few-shot use by the mediator.
    """
    record = _active_negotiations.get(request.thread_id)
    if not record:
        raise HTTPException(status_code=404, detail=f"Negotiation {request.thread_id} not found")

    current_status = record.get("status", "")
    if current_status != "escalated":
        raise HTTPException(
            status_code=400,
            detail=f"Negotiation is not awaiting operator input (status: {current_status})",
        )

    logger.info(
        "Operator decision received",
        thread_id=request.thread_id,
        decision_preview=request.decision[:100],
    )

    try:
        from orchestrator.graph import build_orchestrator

        orchestrator = build_orchestrator()
        config = {"configurable": {"thread_id": request.thread_id}}

        # Resume the interrupted graph with the operator's decision
        result = await orchestrator.ainvoke(
            Command(resume=request.decision),
            config=config,
        )

        _active_negotiations[request.thread_id].update({
            "status": result.get("resolution_status", "resolved"),
            "result": result,
        })

        return OperatorDecisionResponse(
            thread_id=request.thread_id,
            status="resolved",
            message="Operator decision applied. Negotiation resolved.",
        )

    except Exception as e:
        logger.error("Failed to apply operator decision", thread_id=request.thread_id, error=str(e))
        raise HTTPException(status_code=500, detail=f"Failed to apply decision: {str(e)}")
