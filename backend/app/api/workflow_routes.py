import asyncio
from fastapi import APIRouter, Depends, HTTPException, Request
from app.auth.jwt_guard import current_session
from app.mock_enterprise.seed import CUSTOMERS
from app.platform_core.connector_runtime import fetch

router = APIRouter()


@router.get("/api/workflows")
async def workflows(request: Request, s=Depends(current_session)):
    return {
        "workflows": [
            {"workflow_id": w.workflow_id, "name": w.name}
            for w in request.app.state.packs.values()
            if w.workflow_id == "personal_loans" or CUSTOMERS[s.customer_id]["card_id"]
        ]
    }


@router.get("/api/account/snapshot")
async def snapshot(workflow_id: str, s=Depends(current_session)):
    if workflow_id != s.workflow_id:
        raise HTTPException(403, "Workflow mismatch")
    loan = s.workflow_id == "personal_loans"
    systems = ["loans" if loan else "cards", "servicing", "crm"] + (["payments"] if loan else [])
    account, *rest = await asyncio.gather(*(fetch(s, name) for name in systems))
    if not account or s.retired:
        raise HTTPException(503, "Account unavailable")
    return {"account": account, **dict(zip(systems[1:], rest))}
