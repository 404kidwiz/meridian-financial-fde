"""Approval boundary shared by the two channels. Only screen routes call decide()."""

import asyncio
import hashlib
import hmac
import json
import math
import secrets
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.config import settings
from app.domains.evidence import rule as applicable_rule
from app.mock_enterprise import db
from app.platform_core import connector_runtime, telemetry
from app.platform_core.state_store import SessionState

REVIEW_TTL = timedelta(minutes=5)
CHALLENGE_TTL = timedelta(minutes=2)
ATTEMPT_WINDOW = timedelta(minutes=5)
MAX_FAILURES = 3
OTP_THRESHOLD = 100_000
ACTIVE = {"proposed", "awaiting_otp"}
POLICIES = {
    "request_prepayment": "POL-PP-01",
    "request_dispute": "POL-DIS-01",
    "escalate_to_agent": "POL-ESC-01",
}

# The demo runs one worker with an allowlisted set of personas. Reissuing an
# action or switching workflows preserves the budget within a review.
_failures: dict[tuple[str, str], list[datetime]] = {}
_submissions: dict[str, asyncio.Task] = {}


def _now() -> datetime:
    return datetime.now(UTC)


def reset_limits(session: SessionState) -> None:
    _failures.pop((session.tenant_id, session.customer_id), None)


def _attempts(session: SessionState, *, failed: bool = False) -> int:
    key = session.tenant_id, session.customer_id
    now = _now()
    recent = [stamp for stamp in _failures.get(key, []) if stamp > now - ATTEMPT_WINDOW]
    if failed and len(recent) < MAX_FAILURES:
        recent.append(now)
    if failed:
        # Public tenant IDs are short-lived. Discard inactive budgets.
        for other, stamps in list(_failures.items()):
            if stamps[-1] <= now - ATTEMPT_WINDOW:
                del _failures[other]
    if recent:
        _failures[key] = recent
    else:
        _failures.pop(key, None)
    return MAX_FAILURES - len(recent)


class StrictArgs(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)


class Money(StrictArgs):
    amount_cents: int = Field(gt=0)
    currency: Literal["USD"]


class Prepayment(Money):
    strategy: Literal["reduce_term", "reduce_payment"]


class Dispute(Money):
    transaction_id: str = Field(min_length=1, max_length=64)
    merchant: str = Field(min_length=1, max_length=140)


class Escalation(StrictArgs):
    summary: str = Field(min_length=1, max_length=500)


class PendingAction(BaseModel):
    """Internal record. Never serialize this directly into an API response."""

    action_id: str
    tenant_id: str
    principal_id: str
    customer_id: str
    session_id: str
    workflow_id: str
    account_id: str
    operation: Literal["request_prepayment", "request_dispute", "escalate_to_agent"]
    arguments: Prepayment | Dispute | Escalation
    policy_id: str
    policy_version: str
    revision: int
    expires_at: datetime
    idempotency_key: str
    terms_hash: str
    signature: str = ""
    state: str = "proposed"
    reason: str | None = None
    challenge_id: str | None = None
    challenge_expires_at: datetime | None = None
    receipt: dict | None = None

    @property
    def requires_otp(self) -> bool:
        return isinstance(self.arguments, Money) and self.arguments.amount_cents > OTP_THRESHOLD

    def sign(self) -> str:
        bound = self.model_dump(
            mode="json",
            exclude={"signature", "state", "reason", "challenge_id", "challenge_expires_at", "receipt"},
        )
        return _mac("proposal", _canonical(bound))

    def code(self) -> str:
        # Repeated authenticated confirmation can recover the same simulated
        # SMS without storing a plaintext code in SQLite, logs or session data.
        assert self.challenge_id and self.challenge_expires_at
        digest = _mac(
            "otp", f"{self.signature}.{self.challenge_id}.{self.challenge_expires_at.isoformat()}"
        )
        return f"{int(digest, 16) % 1_000_000:06d}"

    def public(self) -> dict:
        data = self.model_dump(
            mode="json",
            include={
                "action_id",
                "operation",
                "policy_id",
                "policy_version",
                "revision",
                "expires_at",
                "state",
                "reason",
            },
            exclude_none=True,
        )
        data.update(
            self.arguments.model_dump(),
            requires_otp=self.requires_otp,
            account_suffix=self.account_id[-4:],
        )
        if self.reason == "locked":
            failures = _failures.get((self.tenant_id, self.customer_id), [])
            if len(failures) >= MAX_FAILURES:
                remaining = failures[0] + ATTEMPT_WINDOW - _now()
                data["retry_after_seconds"] = max(0, math.ceil(remaining.total_seconds()))
        if self.receipt:
            data.update(ticket_id=self.receipt["ticket_id"], receipt=self.receipt, replayed=False)
        return data


def _canonical(value: dict) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def _mac(purpose: str, value: str) -> str:
    return hmac.new(
        settings.jwt_secret.encode(), f"meridian:{purpose}:{value}".encode(), "sha256"
    ).hexdigest()


@dataclass(frozen=True)
class Outcome:
    body: dict
    status: int = 200


def pending(session: SessionState) -> dict | None:
    proposal = session.pending_proposal
    if proposal and datetime.fromisoformat(proposal["expires_at"]) > _now():
        return proposal.copy()
    return None


async def _save(session: SessionState, action: PendingAction, state: str, reason: str | None = None):
    action.state, action.reason = state, reason
    await db.save_action(action.model_dump(mode="json"))
    if state in ACTIVE:
        session.pending_action_id = action.action_id
        session.pending_proposal = action.public()
    elif session.pending_action_id == action.action_id:
        session.pending_action_id = session.pending_proposal = None


async def supersede(session: SessionState, reason: str) -> None:
    """Caller holds session.lock. An already claimed write survives new turns."""
    if session.pending_action_id:
        row = await db.get_action(session.pending_action_id)
        if row and row["state"] in ACTIVE:
            await _save(session, PendingAction.model_validate(row), "superseded", reason)
        session.pending_action_id = session.pending_proposal = None


async def prepare(session: SessionState, terms: dict) -> dict:
    """Caller owns session.lock and has already committed the turn revision."""
    args = terms.copy()
    operation = args.pop("operation")
    account_id = args.pop("account_id")
    policy_id = args.pop("policy_id")
    version = args.pop("policy_version")
    if (
        session.retired
        or account_id != session.active_account_id
        or POLICIES.get(operation) != policy_id
    ):
        raise HTTPException(403, "Request unavailable for this account")
    if operation == "request_prepayment" and session.workflow_id == "personal_loans":
        arguments = Prepayment.model_validate(args)
    elif operation == "request_dispute" and session.workflow_id == "credit_cards":
        arguments = Dispute.model_validate(args)
    elif operation == "escalate_to_agent":
        arguments = Escalation.model_validate(args)
    else:
        raise HTTPException(403, "Operation unavailable for this workflow")
    canonical = {
        "account_id": account_id,
        "operation": operation,
        "arguments": arguments.model_dump(),
        "policy_id": policy_id,
        "policy_version": version,
    }
    action = PendingAction(
        action_id="act_" + secrets.token_hex(16),
        tenant_id=session.tenant_id,
        principal_id=session.principal_id,
        customer_id=session.customer_id,
        session_id=session.session_id,
        workflow_id=session.workflow_id,
        revision=session.revision,
        expires_at=_now() + REVIEW_TTL,
        idempotency_key=secrets.token_hex(24),
        terms_hash=hashlib.sha256(_canonical(canonical).encode()).hexdigest(),
        **canonical,
    )
    action.signature = action.sign()
    await supersede(session, "request_changed")
    await _save(session, action, "proposed")
    return action.public()


async def _load(session: SessionState, action_id: str, *, read_only: bool = False) -> PendingAction:
    row = await db.get_action(action_id)
    # External account and policy reads can outlive the authenticated session.
    # Recheck after the last read, before a proposal can enter submitting.
    if session.expires_at <= _now().timestamp():
        raise HTTPException(401, "Session expired or invalid")
    if (
        session.retired
        or not row
        or any(row[key] != getattr(session, key) for key in ("tenant_id", "customer_id", "workflow_id"))
        or row["account_id"] != session.active_account_id
    ):
        raise HTTPException(404, "Request not found")
    # A new session may retrieve a durable receipt but cannot approve a prior proposal.
    same_owner = row["session_id"] == session.session_id and row["principal_id"] == session.principal_id
    if not same_owner and not (read_only and row["state"] in {"requested", "submitting"}):
        raise HTTPException(404, "Request not found")
    try:
        action = PendingAction.model_validate(row)
    except ValidationError:
        raise HTTPException(409, "Request terms changed") from None
    if action.state in ACTIVE:
        if session.pending_action_id != action_id or not hmac.compare_digest(
            action.signature, action.sign()
        ):
            raise HTTPException(409, "Request terms changed")
        if action.expires_at <= _now() or (
            action.challenge_expires_at and action.challenge_expires_at <= _now()
        ):
            await _save(session, action, "expired", "expired")
    return action


def _terminal(action: PendingAction) -> Outcome:
    return Outcome(action.public(), {"expired": 410, "superseded": 409}.get(action.state, 200))


async def status(session: SessionState, action_id: str) -> Outcome:
    async with session.lock:
        action = await _load(session, action_id, read_only=True)
        if action.state == "submitting" and action_id not in _submissions:
            receipt = await db.receipt(session.tenant_id, session.customer_id, action_id)
            if receipt:
                await _record_receipt(session, action, receipt)
        return _terminal(action)


async def _revalidate(session: SessionState, action: PendingAction) -> str | None:
    """No lock during HTTP. The claimant must reload the action after these reads."""
    escalation = action.operation == "escalate_to_agent"
    system = "loans" if session.workflow_id == "personal_loans" else "cards"
    account, source = await asyncio.gather(
        connector_runtime.fetch(session, system),
        connector_runtime.fetch(session, "crm" if escalation else "policies"),
    )
    if not account or not source:
        return "unavailable"
    if account.get("account_id") != action.account_id:
        return "account_changed"
    rule = applicable_rule({"crm" if escalation else "policies": source}, action.policy_id)
    if not rule:
        return "unavailable"
    if rule.get("version") != action.policy_version:
        return "policy_changed"
    args = action.arguments
    if isinstance(args, Money) and account.get("currency") != args.currency:
        return "account_changed"
    if isinstance(args, Prepayment):
        if "minimum_cents" not in rule or "principal_cents" not in account:
            return "unavailable"
        if not rule["minimum_cents"] <= args.amount_cents < account["principal_cents"]:
            return "amount_changed"
    elif isinstance(args, Dispute):
        txn = next(
            (
                row
                for row in account.get("transactions", [])
                if row["transaction_id"] == args.transaction_id
            ),
            None,
        )
        if (
            not txn
            or txn.get("status") != "posted"
            or txn.get("merchant") != args.merchant
            or txn.get("amount_cents") != args.amount_cents
        ):
            return "transaction_changed"
        if not txn.get("date") or "window_days" not in rule or not account.get("as_of"):
            return "unavailable"
        age = (date.fromisoformat(account["as_of"]) - date.fromisoformat(txn["date"])).days
        if not 0 <= age <= rule["window_days"]:
            return "transaction_changed"
    return None


async def _notify(session: SessionState, action: PendingAction) -> None:
    if session.retired:
        return
    # Submission durability is independent of the call and its provider.
    from app.voice.session_controller import push_context_delta

    delta = {"operation": action.operation, "state": action.state}
    if action.receipt:
        delta["ticket_id"] = action.receipt["ticket_id"]
    try:
        async with asyncio.timeout(1):
            await push_context_delta(session.session_id, delta)
    except (OSError, RuntimeError, TimeoutError):
        # The voice connection may have closed while servicing was in flight.
        with telemetry.span("voice_context") as span:
            span["status"] = "unavailable"


async def _record_receipt(session: SessionState, action: PendingAction, receipt: dict) -> None:
    if (
        receipt.get("action_id") != action.action_id
        or receipt.get("status") != "requested"
        or receipt.get("operation") != action.operation
        or not receipt.get("ticket_id")
        or not receipt.get("requested_at")
    ):
        raise HTTPException(504, "Checking request status")
    # Use only verified fields, even if an internal service returns extra data.
    action.receipt = {
        key: receipt[key] for key in ("ticket_id", "operation", "status", "action_id", "requested_at")
    }
    await _save(session, action, "requested")


async def _submit(session: SessionState, action: PendingAction) -> Outcome:
    """A single shielded dispatch. An ambiguous outcome never creates a new key."""
    payload = action.model_dump(
        mode="json",
        include={
            "action_id",
            "account_id",
            "operation",
            "idempotency_key",
            "terms_hash",
            "arguments",
            "policy_id",
            "policy_version",
        },
    )
    lost = False
    try:
        receipt = await connector_runtime.submit(session, payload)
    except HTTPException as exc:
        if exc.status_code != 504:
            async with session.lock:
                if await db.get_action(action.action_id):
                    await _save(session, action, "failed", "servicing_rejected")
            return Outcome(action.public(), exc.status_code)
        lost = True
        receipt = await db.receipt(session.tenant_id, session.customer_id, action.action_id)
    if receipt:
        async with session.lock:
            if not await db.get_action(action.action_id):
                raise HTTPException(404, "Request was reset")
            await _record_receipt(session, action, receipt)
        await _notify(session, action)
    if lost:
        return Outcome(
            {"action_id": action.action_id, "state": "submitting", "message": "Checking request status"},
            504,
        )
    return Outcome(action.public())


def _challenge(session: SessionState, action: PendingAction) -> Outcome:
    data = action.public()
    data.update(
        challenge_id=action.challenge_id,
        demo_code=action.code(),
        challenge_expires_at=action.challenge_expires_at.isoformat(),
        attempts_remaining=_attempts(session),
    )
    return Outcome(data)


async def _replay(
    action: PendingAction, approved: bool, challenge_id: str | None, otp_code: str | None
) -> Outcome:
    if action.state in {"superseded", "expired"}:
        return _terminal(action)
    if action.state == "declined" and not approved:
        return Outcome(action.public())
    if action.state in {"requested", "submitting"} and approved:
        if challenge_id is not None and (
            challenge_id != action.challenge_id or not hmac.compare_digest(action.code(), otp_code or "")
        ):
            raise HTTPException(409, "Verification no longer active")
        job = _submissions.get(action.action_id)
        if job and action.state == "submitting":
            response = await asyncio.shield(job)
            if response.status != 200:
                return response
            return Outcome({**response.body, "replayed": True})
        return Outcome({**action.public(), "replayed": True})
    return Outcome(action.public(), 409)


async def _claim(
    session: SessionState, action: PendingAction, challenge_id: str | None, otp_code: str | None
) -> Outcome | asyncio.Task:
    if action.requires_otp:
        if not _attempts(session):
            await _save(session, action, "expired", "locked")
            return Outcome({**action.public(), "attempts_remaining": 0}, 410)
        if challenge_id is None:
            if action.state == "proposed":
                action.challenge_id = "otp_" + secrets.token_hex(16)
                action.challenge_expires_at = min(action.expires_at, _now() + CHALLENGE_TTL)
                await _save(session, action, "awaiting_otp")
            return _challenge(session, action)
        if action.state != "awaiting_otp" or challenge_id != action.challenge_id:
            raise HTTPException(409, "Verification no longer active")
        if not hmac.compare_digest(action.code(), otp_code or ""):
            left = _attempts(session, failed=True)
            if not left:
                await _save(session, action, "expired", "locked")
            return Outcome(
                {
                    **action.public(),
                    "attempts_remaining": left,
                    "reason": "wrong_code" if left else "locked",
                },
                400 if left else 410,
            )
    elif challenge_id is not None:
        raise HTTPException(409, "No active verification")
    await _save(session, action, "submitting")
    task = asyncio.create_task(_submit(session, action))
    _submissions[action.action_id] = task
    task.add_done_callback(lambda _: _submissions.pop(action.action_id, None))
    return task


async def decide(
    session: SessionState,
    action_id: str,
    expected_revision: int,
    *,
    approved: bool,
    challenge_id: str | None = None,
    otp_code: str | None = None,
) -> Outcome:
    """Revalidate outside the critical section, then atomically consume the proposal."""
    async with session.lock:
        action = await _load(session, action_id)
        if action.revision != expected_revision:
            return Outcome({**action.public(), "reason": "revision_changed"}, 409)
        if not approved and action.state in ACTIVE:
            await _save(session, action, "declined")
            declined = True
        else:
            declined = False
    if declined:
        await _notify(session, action)
        return Outcome(action.public())
    if action.state not in ACTIVE:
        return await _replay(action, approved, challenge_id, otp_code)

    change = await _revalidate(session, action)
    async with session.lock:
        current = await _load(session, action_id)
        if current.state not in ACTIVE:
            result = None  # Another call won the race. Join it outside the session lock.
        elif current.signature != action.signature:
            raise HTTPException(409, "Request terms changed")
        elif change == "unavailable":
            return Outcome(
                {
                    **current.public(),
                    "reason": change,
                    "message": "We couldn't verify the current terms. Please try again.",
                },
                503,
            )
        elif change:
            await _save(session, current, "superseded", change)
            return _terminal(current)
        else:
            result = await _claim(session, current, challenge_id, otp_code)

    if result is None:
        return await _replay(current, approved, challenge_id, otp_code)
    if isinstance(result, asyncio.Task):
        return await asyncio.shield(result)
    if current.state != action.state:
        await _notify(session, current)
    return result
