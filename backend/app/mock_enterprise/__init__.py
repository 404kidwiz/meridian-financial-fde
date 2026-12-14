"""Internal HTTP adapters and the operator control surface."""

from fastapi import APIRouter

from app.config import settings

from . import crm_api, db, loans_api, payments_api, policy_api, servicing_api
from .chaos import set_chaos
from .policy_api import policy_summary, reload_policies

__all__ = [
    "audit",
    "policy_summary",
    "reload_policies",
    "reset",
    "router",
    "set_chaos",
    "shutdown",
    "startup",
]
router = APIRouter(include_in_schema=False)
for service in (crm_api, loans_api, payments_api, policy_api, servicing_api):
    router.include_router(service.router)


async def startup() -> None:
    await db.init(settings.db_path)


async def shutdown() -> None:
    await db.close()


async def reset(session) -> None:
    await db.reset(session.tenant_id, session.customer_id)
    set_chaos(session.session_id, "normal")
    policy_api.restore()


async def audit(session) -> list[dict]:
    return await db.audits(session.tenant_id, session.customer_id)
