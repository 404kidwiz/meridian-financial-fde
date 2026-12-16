"""Only server-owned labels and measurements enter the trace ring."""

import hashlib
import hmac
import re
import time
from contextlib import contextmanager
from contextvars import ContextVar
from collections import deque
from decimal import Decimal
from app.config import settings
from app.mock_enterprise.seed import PROFILES

_PROFILE_NAMES = re.compile(
    r"\b(?:"
    + "|".join(re.escape(part) for p in PROFILES for part in [p["name"], *p["name"].split()])
    + r")\b",
    re.I,
)

records = deque(maxlen=500)
active = ContextVar("trace", default=None)


def pseudonym(s):
    return hmac.new(settings.jwt_secret.encode(), s.session_id.encode(), hashlib.sha256).hexdigest()[:12]


def redact(text: str) -> str:
    text = re.sub(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)|(?<!\d)(?:\d[ -]){5}\d(?!\d)", "[private]", text)
    text = re.sub(r"(?i)\b(?:otp|passcode|code)\s*[:=]?\s*(?:\d[ -]?){5}\d\b", "[private]", text)
    text = _PROFILE_NAMES.sub("[private]", text)
    text = re.sub(
        r"(?:\+?1[ .-]?)?\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}|\d{3}-\d{2}-\d{4}",
        "[private]",
        text,
    )
    text = re.sub(
        r"(?i)\b(?:bearer\s+|sk-|eyJ|cust_|sess_|LN-|CC-)[\w._/-]+|\S+@\S+|\b\d{6,}\b", "[private]", text
    )
    return re.sub(r"(?i)\b(?:otp|passcode|code)\s*[:=]?\s*\d+", "[private]", text)


class Trace:
    def __init__(self, s, turn, provider):
        self.start = turn.started
        self.turn = turn
        self.deadline = None
        self.data = dict(
            trace_id=turn.trace_id,
            turn_id=turn.turn_id,
            generation=turn.generation,
            session=pseudonym(s),
            provider=provider,
            spans=[],
            metrics={},
        )
        self.finished = False

    def finish(self, outcome):
        if self.finished:
            return
        self.finished = True
        self.data.update(
            duration_ms=round((time.monotonic() - self.start) * 1000, 2),
            outcome=redact(str(outcome))[:60],
        )
        records.appendleft(self.data)
        if active.get() is self:
            active.set(None)


def start(session, turn, provider):
    trace = Trace(session, turn, provider)
    active.set(trace)
    return trace


@contextmanager
def span(name: str, attempt=1):
    t = active.get()
    now = time.monotonic()
    item = dict(name=name, attempt=attempt, status="ok")
    try:
        yield item
    except BaseException:
        item["status"] = "failed"
        raise
    finally:
        if t:
            item.update(
                offset_ms=round((now - t.start) * 1000, 2),
                duration_ms=round((time.monotonic() - now) * 1000, 2),
            )
            t.data["spans"].append(item)


def annotate(trace_id: str, metrics: dict):
    current = active.get()
    record = (
        current.data
        if current and current.data["trace_id"] == trace_id
        else next((r for r in records if r["trace_id"] == trace_id), None)
    )
    if record:
        for key, value in metrics.items():
            if re.fullmatch(r"[a-z_]{1,44}", key) and (
                isinstance(value, (bool, int, float))
                or (
                    key == "interruption_source"
                    and value
                    in (
                        "provider",
                        "client",
                        "text",
                        "verification",
                        "push_to_talk",
                        "controller",
                        "audio_stall",
                    )
                )
                or (
                    key == "recovery_reason"
                    and value
                    in (
                        "timeout",
                        "stalled",
                        "disconnect",
                        "go_away",
                        "invalid_handle",
                        "setup",
                        "silent",
                        "backlog",
                    )
                )
            ):
                record["metrics"][key] = value


def figures(text):
    for match in re.finditer(r"\$\s*([\d,]+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*%", text):
        raw = match[1] or match[2]
        if raw.replace(",", ""):
            yield ("usd" if match[1] else "rate", Decimal(raw.replace(",", "")))


def grounding_warning(text: str, evidence: dict | list) -> bool:
    allowed = set()

    def visit(x, key=""):
        if isinstance(x, dict):
            for k, v in x.items():
                visit(v, k)
        elif isinstance(x, (tuple, list)):
            for v in x:
                visit(v, key)
        elif key.endswith("_cents") and type(x) is int:
            allowed.add(("usd", Decimal(x) / 100))
        elif isinstance(x, str):
            allowed.update(figures(x))
            if ("apr" in key or "rate" in key) and re.fullmatch(r"\d+(?:\.\d+)?", x):
                allowed.add(("rate", Decimal(x)))

    visit(evidence)
    return bool(set(figures(text)) - allowed)
