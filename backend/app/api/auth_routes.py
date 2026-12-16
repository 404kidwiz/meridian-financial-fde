import time
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict
from app.auth.jwt_guard import authenticate, current_session, issue
from app.config import settings
from app.mock_enterprise import db, seed, set_chaos
from app.platform_core import action_guard, preview_limits
from app.platform_core.state_store import MAX_SESSIONS, SessionState, sessions, uid
from app.voice.session_controller import push_context_delta

router = APIRouter()
VOICE_COOKIE = "__Secure-meridian-voice"


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    customer_id: str = "cust_marcus_01"
    workflow_id: Literal["personal_loans", "credit_cards"] = "personal_loans"
    operator: bool = False


async def retire(s, *, ignore_retired: bool = False):
    async with s.lock:
        if s.retired:
            if ignore_retired:
                return
            raise HTTPException(401, "Session retired")
        s.retired = True
        s.generation += 1
        sessions.pop(s.session_id, None)
        await action_guard.supersede(s, "Session closed")
    set_chaos(s.session_id, "normal")
    await push_context_delta(s.session_id, {"kind": "retire"})


@router.post("/api/auth/session")
async def login(body: Login, request: Request, response: Response):
    person = seed.CUSTOMERS.get(body.customer_id)
    if not person or not settings.demo_mode:
        raise HTTPException(403, "Demo persona unavailable")
    account = person["loan_id" if body.workflow_id == "personal_loans" else "card_id"]
    if not account:
        raise HTTPException(403, "Product unavailable")
    auth = request.headers.get("authorization")
    # Public visits get independent ticket, audit and verification scopes.
    isolated = settings.preview_limits or not settings.allow_operator
    tenant = uid("review") if isolated else seed.TENANT
    if not auth and not preview_limits.visits.allow():
        raise HTTPException(429, "Preview visit limit reached. Please try again later.")
    if auth:
        scheme, _, value = auth.partition(" ")
        if scheme.lower() != "bearer":
            raise HTTPException(401, "Invalid authorization")
        previous = authenticate(value)
        tenant = previous.tenant_id
        await retire(previous)
    for old in list(sessions.values()):
        if old.expires_at <= time.time() and not old.retired:
            await retire(old, ignore_retired=True)
            # A profile change retains its visit. Only expired isolated visits
            # lose their synthetic tickets, never the shared operator tenant.
            if old.tenant_id.startswith("review_") and not any(
                active.tenant_id == old.tenant_id for active in sessions.values()
            ):
                await db.reset_tenant(old.tenant_id)
    if len(sessions) >= MAX_SESSIONS:
        raise HTTPException(503, "Demo capacity reached")
    s = SessionState(
        tenant_id=tenant,
        customer_id=body.customer_id,
        workflow_id=body.workflow_id,
        active_account_id=account,
        operator=body.operator and settings.allow_operator,
    )
    # A refresh gets a new tenant. The opaque cookie can recover only an
    # existing rate bucket, never authentication, account state or a ticket.
    owner = previous if auth else None
    if settings.preview_limits and not auth:
        marker = request.cookies.get(VOICE_COOKIE)
        if marker:
            owner = next((v for v in sessions.values() if v.voice_visitor == marker), None)
    if owner is not None:
        s.voice_budget = owner.voice_budget
        s.voice_visitor = owner.voice_visitor
    if settings.preview_limits:
        response.set_cookie(
            VOICE_COOKIE, s.voice_visitor, max_age=3600, path="/api/auth/session",
            secure=True, httponly=True, samesite="strict",
        )
    sessions[s.session_id] = s
    return dict(
        token=issue(s),
        session_id=s.session_id,
        revision=s.revision,
        workflow_id=s.workflow_id,
        customer_id=s.customer_id,
        active_account_id=account,
        operator=s.operator,
        profiles=seed.PROFILES,
        customer=dict(name=person["name"], location=person["location"]),
        scopes=["servicing"] + (["operator"] if s.operator else []),
        capabilities={
            "text": "Live" if settings.openrouter_api_key else "Guided",
            "voice": "Live" if settings.gemini_api_key else "Unavailable",
        },
    )


@router.get("/api/sessions/{session_id}")
async def state(session_id: str, s=Depends(current_session)):
    if session_id != s.session_id:
        raise HTTPException(404, "Unknown session")
    return dict(
        session_id=s.session_id,
        workflow_id=s.workflow_id,
        generation=s.generation,
        revision=s.revision,
        last_scenario=s.last_scenario,
        pending_action=action_guard.pending(s),
    )
