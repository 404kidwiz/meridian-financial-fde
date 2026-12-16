from fastapi import APIRouter

from . import seed
from .context import InternalContext

router = APIRouter()


@router.get("/mock/payments/snapshot")
async def ledger(ctx: InternalContext):
    return {
        "payments": seed.PAYMENTS[ctx.account_id],
        "good_standing": True,
        "waiver_used": ctx.account_id in seed.WAIVER_USED,
    }
