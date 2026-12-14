"""Exercise a running Meridian through HTTP. Read-only, except creating demo sessions.

Defaults to the keyless server. --live runs 20 hosted text calls using synthetic
utterances, requires a configured server and may incur OpenRouter charges.
"""

import argparse
import asyncio
import json
import statistics
import time
import uuid
from urllib.parse import urlsplit
import httpx

LOANS = [
    (
        "Why did my payment increase and what if I pay $5,000 extra?",
        "payment_change",
        "scenario_comparison",
    ),
    ("What if $2,000 instead?", "scenario_comparison"),
    ("Show failed payments in the last six months.", "failed_payments"),
    ("Am I eligible for early payoff?", "eligibility"),
    ("Check my last payment", "result"),
    ("Why was my previous EMI different from my current one?", "payment_change"),
    ("What are my options?", "eligibility"),
    ("How much would I save if I made an extra payment of $1,500?", "scenario_comparison"),
]
CARDS = [
    ("Review the $489 Apex Cloud Digital charge", "transaction_review"),
    ("Show the posted charge on my credit card", "transaction_review"),
]


async def run(base: str, live: bool):
    if urlsplit(base).hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise SystemExit("Use the local demo URL.")
    data = []
    async with httpx.AsyncClient(base_url=base, trust_env=False, timeout=15) as client:
        assert (await client.get("/api/health")).json()["status"] == "ok"
        for _ in range(2 if live else 1):
            for workflow, tests in (("personal_loans", LOANS), ("credit_cards", CARDS)):
                session = (
                    (
                        await client.post(
                            "/api/auth/session", json={"workflow_id": workflow, "operator": True}
                        )
                    )
                    .raise_for_status()
                    .json()
                )
                headers = {"Authorization": "Bearer " + session["token"]}
                if live != (session["capabilities"]["text"] == "Live"):
                    raise SystemExit(
                        "Choose --live for a configured text provider or run a keyless server."
                    )
                view = (
                    (
                        await client.get(
                            "/api/account/snapshot", headers=headers, params={"workflow_id": workflow}
                        )
                    )
                    .raise_for_status()
                    .json()
                )
                assert view["account"]["account_id"] == session["active_account_id"]
                for message, *expected in tests if live else tests[:2]:
                    body = dict(
                        session_id=session["session_id"],
                        workflow_id=workflow,
                        client_turn_id=uuid.uuid4().hex,
                        message=message,
                    )
                    start = time.monotonic()
                    first = None
                    events = []
                    async with client.stream("POST", "/api/chat/turn", headers=headers, json=body) as r:
                        r.raise_for_status()
                        async for row in r.aiter_lines():
                            if row.startswith("data:"):
                                e = json.loads(row[5:])
                                events.append(e)
                                if first is None and e["type"] in ("calculation", "delta"):
                                    first = round((time.monotonic() - start) * 1000, 1)
                    total = round((time.monotonic() - start) * 1000, 1)
                    cards = [x for x in events if x["type"] == "calculation"]
                    assert not any(e["type"] == "pending_action" for e in events)
                    assert events[-1]["type"] == "done"
                    ok = set(expected) <= {x["kind"] for x in cards} and events[-1]["text_mode"] == (
                        "Live" if live else "Guided"
                    )
                    if "instead?" in message:
                        ok = ok and any(c.get("amount_cents") == 200000 for c in cards)
                    data.append(
                        dict(
                            expected=expected,
                            received=[x["kind"] for x in cards],
                            first_ms=first,
                            total_ms=total,
                            mode=events[-1]["text_mode"],
                            ok=ok,
                        )
                    )
                    print(json.dumps(data[-1]), flush=True)
                    if live and len(data) >= 2 and all(x["mode"] == "Degraded" for x in data[-2:]):
                        raise SystemExit("Two consecutive provider failures. Stopped hosted trials.")
    totals = [s["total_ms"] for s in data]
    print(
        f"{sum(x['ok'] for x in data)}/{len(data)} verified, median {statistics.median(totals):.1f} ms, range {min(totals)}–{max(totals)} ms"
    )
    return all(x["ok"] for x in data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    raise SystemExit(0 if asyncio.run(run(args.base, args.live)) else 1)
