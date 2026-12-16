"""Internal-only request boundary for all five mock services."""

from dataclasses import dataclass
from secrets import compare_digest
from typing import Annotated

from fastapi import Depends, HTTPException, Request

from app.config import settings
from app.platform_core.state_store import sessions

from . import chaos, seed


@dataclass(frozen=True)
class Context:
    tenant_id: str
    customer_id: str
    session_id: str
    account_id: str

    @property
    def product(self) -> str:
        return "personal_loans" if self.account_id in seed.LOANS else "credit_cards"


async def context(request: Request) -> Context:
    headers = request.headers
    secret = headers.get("x-internal-secret", "")
    if not secret or not compare_digest(secret.encode(), settings.internal_secret.encode()):
        raise HTTPException(403, "Internal access required")
    tenant = headers.get("x-tenant-id")
    customer = headers.get("x-customer-id")
    session = headers.get("x-session-id")
    account = headers.get("x-account-id")
    owner = seed.CUSTOMERS.get(customer)
    isolated = settings.preview_limits or not settings.allow_operator
    visit = sessions.get(session) if session else None
    if isolated:
        if (
            not visit
            or visit.retired
            or (tenant, customer, account)
            != (visit.tenant_id, visit.customer_id, visit.active_account_id)
        ):
            raise HTTPException(403, "Invalid review scope")
    if (
        (not isolated and tenant != seed.TENANT)
        or not owner
        or not session
        or not account
        or account not in (owner["loan_id"], owner["card_id"])
    ):
        raise HTTPException(403, "Invalid resource scope")
    system = request.url.path.split("/")[2]
    if (
        system in {"loans", "payments"}
        and account not in seed.LOANS
        or system == "cards"
        and account not in seed.CARDS
    ):
        raise HTTPException(403, "Invalid product")
    await chaos.delay(session, system, 2 if headers.get("x-attempt") == "2" else 1)
    return Context(tenant, customer, session, account)


InternalContext = Annotated[Context, Depends(context)]
