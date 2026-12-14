from fastapi import APIRouter

from . import seed
from .context import InternalContext

router = APIRouter()


@router.get("/mock/loans/snapshot")
async def loan(ctx: InternalContext):
    return {"account_id": ctx.account_id, **seed.LOANS[ctx.account_id]}


@router.get("/mock/cards/snapshot")
async def card(ctx: InternalContext):
    return {"account_id": ctx.account_id, **seed.CARDS[ctx.account_id]}
