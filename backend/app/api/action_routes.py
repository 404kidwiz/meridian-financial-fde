"""The only user-facing endpoints that authorize a write."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.auth.jwt_guard import current_session
from app.platform_core import action_guard, telemetry
from app.platform_core.state_store import SessionState, TurnContext

router = APIRouter(prefix="/api/actions", tags=["actions"])
Session = Annotated[SessionState, Depends(current_session)]


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    session_id: str = Field(min_length=1, max_length=100)
    expected_revision: int = Field(ge=0)


class Confirm(Approval):
    approved: bool


class Verify(Approval):
    challenge_id: str = Field(min_length=1, max_length=100)
    otp_code: str = Field(pattern=r"^[0-9]{6}$", repr=False)


def _response(result: action_guard.Outcome) -> JSONResponse:
    return JSONResponse(result.body, status_code=result.status, headers={"Cache-Control": "no-store"})


async def _decide(session: SessionState, action_id: str, request: Approval, **kwargs) -> JSONResponse:
    if session.session_id != request.session_id:
        raise HTTPException(403, "Wrong session")
    trace = telemetry.start(session, TurnContext(generation=session.generation), "ActionGuard")
    outcome = "rejected"
    try:
        result = await action_guard.decide(session, action_id, request.expected_revision, **kwargs)
        outcome = result.body.get("reason") or result.body["state"]
        return _response(result)
    finally:
        trace.finish(outcome)


@router.post("/{action_id}/confirm")
async def confirm(action_id: str, request: Confirm, session: Session):
    return await _decide(session, action_id, request, approved=request.approved)


@router.post("/{action_id}/verify")
async def verify(action_id: str, request: Verify, session: Session):
    return await _decide(
        session,
        action_id,
        request,
        approved=True,
        challenge_id=request.challenge_id,
        otp_code=request.otp_code,
    )


@router.get("/{action_id}")
async def action_status(action_id: str, session: Session):
    return _response(await action_guard.status(session, action_id))
