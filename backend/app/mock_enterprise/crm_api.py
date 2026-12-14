from fastapi import APIRouter

from . import db, policy_api, seed
from .context import InternalContext

router = APIRouter()


@router.get("/mock/crm/snapshot")
async def customer(ctx: InternalContext):
    person = seed.CUSTOMERS[ctx.customer_id]
    return {
        "name": person["name"],
        "location": person["location"],
        "interaction_history": await db.interactions(ctx),
        "escalation_policy": policy_api.select(ctx)["POL-ESC-01"],
    }
