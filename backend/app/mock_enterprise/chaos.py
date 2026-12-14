"""Session-scoped faults. The normal path varies latency but never randomly fails."""

import asyncio
import random
from collections import OrderedDict
from dataclasses import dataclass, field

from fastapi import HTTPException

PROFILES = {
    "crm": (40, 90, 0.02),
    "loans": (150, 350, 0.05),
    "cards": (150, 350, 0.05),
    "payments": (300, 900, 0.08),
    "policies": (20, 60, 0),
    "servicing": (200, 500, 0),
}
PRESETS = {
    "normal",
    "slow_payments",
    "payments_unavailable",
    "policy_unavailable",
    "lost_receipt",
    "resilience",
}


@dataclass
class Faults:
    preset: str
    # Independent streams keep samples reproducible across different HTTP completion orders.
    streams: dict = field(
        default_factory=lambda: {name: random.Random(f"20261214/{name}") for name in PROFILES}
    )


_normal = Faults("normal")
_sessions: OrderedDict[str, Faults] = OrderedDict()


def set_chaos(session_id: str, preset: str) -> None:
    if preset not in PRESETS:
        raise HTTPException(422, "Unknown fault preset")
    _sessions.pop(session_id, None)
    if preset == "normal":
        return
    _sessions[session_id] = Faults(preset)
    if len(_sessions) > 1024:
        _sessions.popitem(last=False)


def preset(session_id: str) -> str:
    return _sessions[session_id].preset if session_id in _sessions else "normal"


async def delay(session_id: str, system: str, attempt: int) -> None:
    faults = _sessions.get(session_id, _normal)
    stream = faults.streams[system]
    low, high, rate = PROFILES[system]
    ms = stream.randint(low, high)
    fail = False
    if system == "payments" and faults.preset == "slow_payments":
        ms = 1500
    elif system == "payments" and faults.preset == "payments_unavailable":
        ms, fail = (40, True) if attempt == 1 else (3000, True)
    elif system == "policies" and faults.preset == "policy_unavailable":
        fail = True
    elif faults.preset == "resilience" and stream.random() < rate:
        fail = True
        if system != "crm" and stream.random() < 0.5:
            ms = 3000
    await asyncio.sleep(ms / 1000)
    if fail:
        raise HTTPException(503, f"{system} unavailable")
