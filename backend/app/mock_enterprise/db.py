"""One worker, one WAL connection. The lock covers only SQLite transactions."""

import asyncio
import hashlib
import json
import secrets
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import aiosqlite
from fastapi import HTTPException

from . import policy_api
from .context import Context

_SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA busy_timeout=5000;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS actions (
    action_id TEXT PRIMARY KEY, tenant_id TEXT NOT NULL, customer_id TEXT NOT NULL,
    session_id TEXT NOT NULL, terms_hash TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS actions_owner ON actions (tenant_id, customer_id);
CREATE TABLE IF NOT EXISTS requests (
    ticket_id TEXT PRIMARY KEY, action_id TEXT UNIQUE NOT NULL REFERENCES actions(action_id),
    tenant_id TEXT NOT NULL, customer_id TEXT NOT NULL, account_id TEXT NOT NULL,
    operation_type TEXT NOT NULL, idempotency_key TEXT NOT NULL, terms_hash TEXT NOT NULL,
    receipt TEXT NOT NULL, UNIQUE (tenant_id,customer_id,operation_type,idempotency_key)
);
CREATE INDEX IF NOT EXISTS requests_owner ON requests (tenant_id,customer_id,account_id);
CREATE TABLE IF NOT EXISTS crm_history (
    ticket_id TEXT PRIMARY KEY REFERENCES requests(ticket_id) ON DELETE CASCADE,
    summary TEXT NOT NULL, timestamp TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
    tenant_id TEXT NOT NULL, customer_id TEXT NOT NULL, action_id TEXT NOT NULL,
    ticket_id TEXT UNIQUE, event TEXT NOT NULL, timestamp TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS audit_owner ON audit (tenant_id,customer_id);
"""
_connection: aiosqlite.Connection | None = None
_lock = asyncio.Lock()
_request_version = object()


def request_version() -> object | None:
    """Single-worker invalidation token only. Receipt data still travels over HTTP."""
    return _request_version if _connection is not None and not _lock.locked() else None


async def init(path: str) -> None:
    global _connection, _lock
    if _connection is not None:
        await close()
    _lock = asyncio.Lock()
    _connection = await aiosqlite.connect(path, isolation_level=None)
    _connection.row_factory = aiosqlite.Row
    try:
        await _connection.executescript(_SCHEMA)
    except BaseException:
        await close()
        raise


async def close() -> None:
    global _connection, _request_version
    async with _lock:
        _request_version = object()
        if _connection is not None:
            await _connection.close()
            _connection = None


@asynccontextmanager
async def _transaction(*, writes_requests=False):
    global _request_version
    async with _lock:
        assert _connection is not None
        try:
            await _connection.execute("BEGIN IMMEDIATE")
            yield _connection
            await _connection.commit()
        except BaseException:
            await _connection.rollback()
            raise
        finally:
            # A cancelled commit can have succeeded on the SQLite worker thread.
            if writes_requests:
                _request_version = object()


async def _read(sql, params):
    async with _lock:
        assert _connection is not None
        return await _connection.execute_fetchall(sql, params)


async def reset(tenant_id: str, customer_id: str) -> None:
    async with _transaction(writes_requests=True) as conn:
        for table in ("requests", "actions", "audit"):
            await conn.execute(
                f"DELETE FROM {table} WHERE tenant_id=? AND customer_id=?", (tenant_id, customer_id)
            )


async def reset_tenant(tenant_id: str) -> None:
    async with _transaction(writes_requests=True) as conn:
        for table in ("requests", "actions", "audit"):
            await conn.execute(f"DELETE FROM {table} WHERE tenant_id=?", (tenant_id,))


async def save_action(data: dict) -> None:
    async with _transaction() as conn:
        cursor = await conn.execute(
            """INSERT INTO actions VALUES(?,?,?,?,?,?)
               ON CONFLICT(action_id) DO UPDATE SET payload=excluded.payload
               WHERE actions.tenant_id=excluded.tenant_id AND actions.customer_id=excluded.customer_id
               AND actions.session_id=excluded.session_id AND actions.terms_hash=excluded.terms_hash""",
            (
                data["action_id"],
                data["tenant_id"],
                data["customer_id"],
                data["session_id"],
                data["terms_hash"],
                json.dumps(data),
            ),
        )
        if not cursor.rowcount:
            raise HTTPException(409, "Request identity changed")


async def get_action(action_id: str) -> dict | None:
    rows = await _read("SELECT payload FROM actions WHERE action_id=?", (action_id,))
    return json.loads(rows[0]["payload"]) if rows else None


async def receipt(tenant_id: str, customer_id: str, action_id: str) -> dict | None:
    rows = await _read(
        "SELECT receipt FROM requests WHERE tenant_id=? AND customer_id=? AND action_id=?",
        (tenant_id, customer_id, action_id),
    )
    return json.loads(rows[0]["receipt"]) if rows else None


async def receipts(ctx: Context) -> list[dict]:
    rows = await _read(
        """SELECT receipt FROM requests WHERE tenant_id=? AND customer_id=? AND account_id=?
           ORDER BY rowid DESC""",
        (ctx.tenant_id, ctx.customer_id, ctx.account_id),
    )
    return [json.loads(row["receipt"]) for row in rows]


async def interactions(ctx: Context) -> list[dict]:
    rows = await _read(
        """SELECT h.ticket_id,h.summary,h.timestamp FROM crm_history h JOIN requests r USING(ticket_id)
           WHERE r.tenant_id=? AND r.customer_id=? AND r.account_id=? ORDER BY h.rowid DESC LIMIT 100""",
        (ctx.tenant_id, ctx.customer_id, ctx.account_id),
    )
    return [dict(row) for row in rows]


async def audit(tenant_id: str, customer_id: str, event: str, action_id: str) -> None:
    async with _transaction() as conn:
        await conn.execute(
            "INSERT INTO audit VALUES(?,?,?,NULL,?,?)",
            (tenant_id, customer_id, action_id, event, datetime.now(UTC).isoformat()),
        )


async def audits(tenant_id: str, customer_id: str) -> list[dict]:
    rows = await _read(
        """SELECT event,timestamp,ticket_id FROM audit WHERE tenant_id=? AND customer_id=?
           ORDER BY rowid DESC LIMIT 100""",
        (tenant_id, customer_id),
    )
    return [dict(row) for row in rows]


def _validate_hash(payload: dict) -> None:
    keys = ("account_id", "operation", "arguments", "policy_id", "policy_version")
    canonical = json.dumps({k: payload[k] for k in keys}, sort_keys=True, separators=(",", ":"))
    if hashlib.sha256(canonical.encode()).hexdigest() != payload["terms_hash"]:
        raise HTTPException(409, "Request terms changed")


async def create_request(ctx: Context, payload: dict) -> dict:
    """Replay matching receipts before examining today's rules or approval state."""
    _validate_hash(payload)
    action_id = payload["action_id"]
    operation = payload["operation"]
    identity = (ctx.tenant_id, ctx.customer_id, operation, payload["idempotency_key"])
    async with _transaction(writes_requests=True) as conn:
        existing = await conn.execute_fetchall(
            """SELECT action_id,terms_hash,receipt FROM requests
               WHERE tenant_id=? AND customer_id=? AND operation_type=? AND idempotency_key=?""",
            identity,
        )
        if existing:
            row = existing[0]
            if row["terms_hash"] != payload["terms_hash"] or row["action_id"] != action_id:
                raise HTTPException(409, "Idempotency conflict")
            return dict(json.loads(row["receipt"]), replayed=True)

        rows = await conn.execute_fetchall(
            """SELECT payload FROM actions WHERE action_id=? AND tenant_id=? AND customer_id=?
               AND session_id=?""",
            (action_id, ctx.tenant_id, ctx.customer_id, ctx.session_id),
        )
        if not rows:
            raise HTTPException(403, "Missing approval")
        stored = json.loads(rows[0]["payload"])
        if stored["state"] != "submitting" or any(stored.get(k) != v for k, v in payload.items()):
            raise HTTPException(409, "Approval does not match these terms")
        rule = policy_api.select(ctx).get(payload["policy_id"])
        if not rule or rule["version"] != payload["policy_version"]:
            raise HTTPException(409, "Policy changed")

        # Serialize the duplicate check with the insert. A retry of the same
        # approved action has already returned its original receipt above.
        if operation == "request_dispute":
            duplicates = await conn.execute_fetchall(
                """SELECT 1 FROM requests WHERE tenant_id=? AND customer_id=? AND account_id=?
                   AND operation_type=? AND json_extract(receipt, '$.transaction_id')=? LIMIT 1""",
                (
                    ctx.tenant_id,
                    ctx.customer_id,
                    ctx.account_id,
                    operation,
                    payload["arguments"]["transaction_id"],
                ),
            )
            if duplicates:
                raise HTTPException(409, "Dispute already requested")
        ticket = "SR-" + secrets.token_hex(6).upper()
        timestamp = datetime.now(UTC).isoformat()
        result = dict(
            action_id=action_id,
            ticket_id=ticket,
            operation=operation,
            status="requested",
            requested_at=timestamp,
            account_suffix=ctx.account_id[-4:],
            **payload["arguments"],
        )
        await conn.execute(
            """INSERT INTO requests (ticket_id,action_id,tenant_id,customer_id,operation_type,
               idempotency_key,account_id,terms_hash,receipt) VALUES(?,?,?,?,?,?,?,?,?)""",
            (ticket, action_id, *identity, ctx.account_id, payload["terms_hash"], json.dumps(result)),
        )
        if operation == "escalate_to_agent":
            await conn.execute(
                "INSERT INTO crm_history VALUES(?,?,?)",
                (ticket, payload["arguments"]["summary"], timestamp),
            )
        await conn.execute(
            "INSERT INTO audit VALUES(?,?,?,?,?,?)",
            (ctx.tenant_id, ctx.customer_id, action_id, ticket, "request_created", timestamp),
        )
        return dict(result, replayed=False)
