"""A bounded, single-worker session registry. No financial records live here."""

import asyncio
import time
import secrets
from dataclasses import dataclass, field
from typing import TypedDict

from app.platform_core import preview_limits

TTL = 3600
MAX_SESSIONS = 2048


def uid(prefix: str) -> str:
    return prefix + "_" + secrets.token_hex(12)


class ScenarioContext(TypedDict, total=False):
    amount_cents: int
    strategy: str
    currency: str
    intent: str
    policy_version: str
    effective_date: str
    awaiting_strategy: bool
    transaction_id: str


@dataclass
class TurnContext:
    generation: int
    turn_id: str = field(default_factory=lambda: uid("turn"))
    trace_id: str = field(default_factory=lambda: uid("trace"))
    started: float = field(default_factory=time.monotonic)
    events: asyncio.Queue = field(default_factory=asyncio.Queue)
    seq: int = 0

    def event(self, event_type: str, **fields):
        self.seq += 1
        return {
            **fields,
            "type": event_type,
            "turn_id": self.turn_id,
            "generation": self.generation,
            "seq": self.seq,
        }


@dataclass
class SessionState:
    customer_id: str = "cust_marcus_01"
    workflow_id: str = "personal_loans"
    active_account_id: str = "LN-2025-88412"
    session_id: str = field(default_factory=lambda: uid("sess"))
    principal_id: str = field(default_factory=lambda: uid("user"))
    tenant_id: str = "demo_us"
    expires_at: int = field(default_factory=lambda: int(time.time()) + TTL)
    operator: bool = False
    generation: int = 0
    revision: int = 0
    last_completed_turn_id: str | None = None
    last_scenario: ScenarioContext | None = None
    currency: str | None = None
    currency_strategy: str | None = None
    pending_action_id: str | None = None
    pending_proposal: dict | None = None
    retired: bool = False
    history: list[dict] = field(default_factory=list)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    text_degraded: bool = False
    voice_visitor: str = field(default_factory=lambda: uid("visitor"), repr=False)
    voice_budget: preview_limits.HourlyLimit = field(
        default_factory=lambda: preview_limits.HourlyLimit(preview_limits.MAX_VISIT_ATTEMPTS)
    )

    def provider_scenario(self):
        if self.last_scenario is None:
            return None
        return {key: value for key, value in self.last_scenario.items() if key != "transaction_id"}

    def current(self, turn: TurnContext) -> bool:
        return self.generation == turn.generation and not self.retired and self.expires_at > time.time()


sessions: dict[str, SessionState] = {}
