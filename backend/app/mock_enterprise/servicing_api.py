from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from . import chaos, db
from .context import InternalContext

router = APIRouter()


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    action_id: str
    account_id: str
    operation: Literal["request_prepayment", "request_dispute", "escalate_to_agent"]
    idempotency_key: str
    terms_hash: str
    arguments: dict
    policy_id: str
    policy_version: str


@router.post("/mock/servicing/requests")
async def submit(payload: Submission, ctx: InternalContext):
    if ctx.account_id != payload.account_id:
        raise HTTPException(403, "Invalid account")
    receipt = await db.create_request(ctx, payload.model_dump())
    if not receipt["replayed"] and chaos.preset(ctx.session_id) == "lost_receipt":
        chaos.set_chaos(ctx.session_id, "normal")
        raise HTTPException(504, "Response unavailable")
    return receipt


@router.get("/mock/servicing/snapshot")
async def snapshot(ctx: InternalContext):
    return {"requests": await db.receipts(ctx)}
