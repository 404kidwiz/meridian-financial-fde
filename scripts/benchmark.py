"""Run from backend with uv run python ../scripts/benchmark.py. No provider calls."""

import argparse
import asyncio
import hashlib
import importlib.metadata
import json
import math
import os
import platform
import socket
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[1]
JOURNEYS = {
    "L1": (
        "Why did my payment increase and what if I pay $5,000 extra?",
        ["payment_change", "scenario_comparison"],
    ),
    "L2": ("Show failed payments in the last six months.", ["failed_payments"]),
    "L3": ("Am I eligible for early payoff?", ["eligibility"]),
    "C1": ("Review the $489 Apex Cloud Digital charge", ["transaction_review"]),
}
SEED = 20261214


def elapsed(start):
    return round((time.monotonic() - start) * 1000, 2)


def distribution(values):
    data = sorted(values)
    if not data:
        return {"n": 0}
    summary = {"n": len(data), "min": min(data), "max": max(data)}
    for p, minimum in [(50, 2), (95, 20), (99, 100)]:
        if len(data) >= minimum:
            summary[f"p{p}"] = data[math.ceil(len(data) * p / 100) - 1]
    return summary


async def login(client, journey):
    response = await client.post(
        "/api/auth/session",
        json={
            "operator": True,
            "customer_id": "cust_elena_02" if journey == "L3" else "cust_marcus_01",
            "workflow_id": "credit_cards" if journey == "C1" else "personal_loans",
        },
    )
    session = response.raise_for_status().json()
    if session["capabilities"] != {"text": "Guided", "voice": "Unavailable"}:
        raise RuntimeError("Expected zero-key mode")
    return session, {"Authorization": "Bearer " + session["token"]}


async def stream(client, user, message):
    session, headers = user
    body = {
        "session_id": session["session_id"],
        "workflow_id": session["workflow_id"],
        "client_turn_id": uuid4().hex,
        "message": message,
    }
    start = time.monotonic()
    events = []
    first = None
    async with client.stream("POST", "/api/chat/turn", json=body, headers=headers) as response:
        response.raise_for_status()
        async for line in response.aiter_lines():
            if line.startswith("data:"):
                event = json.loads(line[5:])
                if first is None and event["type"] in ("calculation", "delta", "pending_action"):
                    first = elapsed(start)
                events.append(event)
    return events, first, elapsed(start)


async def measure(client, user, journey, preset="normal", barrier=None, inspector=None):
    result = {"journey": journey, "preset": preset}
    start = time.monotonic()
    try:
        message, expected = JOURNEYS[journey]
        try:
            events, first, total = await stream(client, user, message)
        finally:
            # Inspector downloads must not compete with timed customer requests.
            if barrier:
                await barrier.wait()
        result.update(first_ms=first, total_ms=total)
        cards = [e for e in events if e["type"] == "calculation"]
        if not events or events[-1]["type"] != "done" or first is None:
            raise RuntimeError("incomplete_stream")
        trace_id = events[-1]["trace_id"]
        async with inspector or asyncio.Semaphore(1):
            traces = (
                (await client.get("/api/telemetry/traces", headers=user[1]))
                .raise_for_status()
                .json()["traces"]
            )
        trace = next(t for t in traces if t["trace_id"] == trace_id)
        spans = trace["spans"]
        result.update(
            trace=trace,
            missing=[field for c in cards for field in c.get("missing_fields", [])],
            retries=sum(s["attempt"] > 1 for s in spans),
            calculation_ms=[s["duration_ms"] for s in spans if s["name"] == "calculation"],
        )
        if [c["kind"] for c in cards] != expected:
            raise RuntimeError("wrong_evidence")
        if preset == "payments_unavailable":
            if (
                "fee_cents" in cards[0]
                or cards[0].get("rate_change_cents") != 620
                or result["missing"] != ["fee_cents"]
                or not result["retries"]
            ):
                raise RuntimeError("bad_partial")
        elif result["missing"] or trace["outcome"] != "completed":
            raise RuntimeError("unexpected_partial")
        elif journey == "L1" and (cards[0]["fee_cents"] != 3500 or cards[1]["amount_cents"] != 500000):
            raise RuntimeError("wrong_values")
        elif journey == "L2" and {p["payment_id"] for p in cards[0]["payments"]} != {
            "PAY-9041",
            "PAY-9118",
        }:
            raise RuntimeError("wrong_payments")
        elif journey == "C1" and cards[0]["transaction_id"] != "TXN-CC-7721":
            raise RuntimeError("wrong_transaction")
        elif journey == "L3" and cards[0]["completed_payments"] != 4:
            raise RuntimeError("wrong_customer")
        result["ok"] = True
    except (httpx.HTTPError, RuntimeError, KeyError, ValueError, StopIteration, IndexError) as exc:
        result.setdefault("total_ms", elapsed(start))
        result.update(ok=False, error=str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__)
    return result


async def configure(client, user, preset):
    (await client.post("/api/chaos/config", headers=user[1], json={"preset": preset})).raise_for_status()


async def operation(client, user, case):
    session, headers = user
    amount = "2,000" if case == "otp" else "500"
    events, _, _ = await stream(client, user, f"Request a ${amount} prepayment to reduce term")
    proposal = next(e for e in events if e["type"] == "pending_action")
    url = "/api/actions/" + proposal["action_id"]
    body = {"session_id": session["session_id"], "expected_revision": proposal["revision"]}
    if case == "lost_receipt":
        await configure(client, user, "lost_receipt")

    async def confirm():
        return await client.post(url + "/confirm", headers=headers, json={**body, "approved": True})

    start = time.monotonic()
    replies = await asyncio.gather(*(confirm() for _ in range(2 if case == "race" else 1)))
    first = replies[0]
    if case == "otp":
        inbox = first.raise_for_status().json()
        verified = await client.post(
            url + "/verify",
            headers=headers,
            json={**body, "challenge_id": inbox["challenge_id"], "otp_code": inbox["demo_code"]},
        )
        verified.raise_for_status()
        receipt = verified.json()
    elif case == "lost_receipt":
        receipt = (await client.get(url, headers=headers)).raise_for_status().json()
    else:
        receipt = first.raise_for_status().json()
    duration = elapsed(start)
    original = receipt.get("ticket_id")
    replay = (await confirm()).raise_for_status().json()
    snapshot = (
        (await client.get("/api/account/snapshot?workflow_id=personal_loans", headers=headers))
        .raise_for_status()
        .json()
    )
    audit = (
        (await client.get("/api/telemetry/traces", headers=headers)).raise_for_status().json()["audit"]
    )
    tickets = [r for r in snapshot["servicing"]["requests"] if r["action_id"] == proposal["action_id"]]
    entries = [a for a in audit if a["ticket_id"] == original]
    ok = bool(
        original
        and receipt["state"] == "requested"
        and replay["ticket_id"] == original
        and replay["replayed"]
        and len(entries) == len(tickets) == 1
        and tickets[0]["ticket_id"] == original
        and snapshot["account"]["principal_cents"] == 1802323
    )
    if case == "lost_receipt":
        ok = ok and first.status_code == 504
    if case == "race":
        ok = ok and all(r.json().get("ticket_id") == original for r in replies)
    return {
        "case": case,
        "ok": ok,
        "duration_ms": duration,
        "approval_http": [r.status_code for r in replies],
        "tickets": len(tickets),
        "audit_events": len(entries),
        "replayed": replay["replayed"],
    }


async def run(client):
    warmup = await measure(client, await login(client, "L1"), "L1")
    report = {"warmup": warmup, "load": [], "chaos": [], "actions": []}
    for concurrency, waves in ((1, 20), (10, 4), (50, 4)):
        rows = []
        start = time.monotonic()
        for wave in range(waves):
            kinds = [list(JOURNEYS)[(i + wave) % 4] for i in range(concurrency)]
            users = await asyncio.gather(*(login(client, j) for j in kinds))
            barrier = asyncio.Barrier(concurrency)
            inspector = asyncio.Semaphore(5)
            rows.extend(
                await asyncio.gather(
                    *(
                        measure(client, u, j, barrier=barrier, inspector=inspector)
                        for u, j in zip(users, kinds, strict=True)
                    )
                )
            )
        summary = {
            "concurrency": concurrency,
            "wall_ms": elapsed(start),
            "waves": waves,
            "completed": sum(r["ok"] for r in rows),
            "errors": sum(not r["ok"] for r in rows),
            "first_ms": distribution([r["first_ms"] for r in rows if r.get("first_ms") is not None]),
            "total_ms": distribution([r["total_ms"] for r in rows]),
            "calculation_ms": distribution([v for r in rows for v in r.get("calculation_ms", [])]),
        }
        print(summary, flush=True)
        report["load"].append({**summary, "samples": rows})
    user = await login(client, "L1")
    for preset in ("normal", "slow_payments", "payments_unavailable", "normal"):
        await configure(client, user, preset)
        row = await measure(client, user, "L1", preset)
        print(preset, row["total_ms"], row["ok"], flush=True)
        report["chaos"].append(row)
    for case in ("race", "otp", "lost_receipt"):
        result = await operation(client, user, case)
        print(result, flush=True)
        report["actions"].append(result)
    return report


def metadata():
    data = {
        "timestamp": datetime.now(UTC).isoformat(),
        "os": platform.system(),
        "release": platform.release(),
        "arch": platform.machine(),
        "logical_cpu": os.cpu_count(),
        "python": platform.python_version(),
        "dependencies": {
            key: importlib.metadata.version(key) for key in ("fastapi", "uvicorn", "httpx", "aiosqlite")
        },
        "model": None,
        "mode": "Guided",
        "seed": SEED,
        "deadline_ms": 2500,
        "workers": 1,
        "workload": {key: prompt for key, (prompt, _) in JOURNEYS.items()},
        "warmup_turns_excluded": 1,
    }
    if sys.platform == "darwin":
        for key in ("machdep.cpu.brand_string", "hw.memsize"):
            data[key] = subprocess.check_output(["sysctl", "-n", key], text=True).strip()
    git = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=False
    )
    data["commit"] = git.stdout.strip() if git.returncode == 0 else None
    digest = hashlib.sha256()
    for directory in (ROOT / "backend/app", ROOT / "workflows"):
        for file in sorted(directory.rglob("*")):
            if file.suffix in {".py", ".yaml"}:
                digest.update(str(file.relative_to(ROOT)).encode())
                digest.update(file.read_bytes())
    data["source_sha256"] = digest.hexdigest()
    return data


async def main(port, output):
    base = f"http://127.0.0.1:{port}"
    meta = metadata()
    # Fail before launching if a different listener already owns the selected port.
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", port))
    with tempfile.TemporaryDirectory() as folder:
        env = {
            **os.environ,
            "DB_PATH": str(Path(folder) / "run.sqlite"),
            "OPENROUTER_API_KEY": "",
            "GEMINI_API_KEY": "",
            "INTERNAL_BASE_URL": base,
            "DEMO_MODE": "true",
            "ALLOW_OPERATOR": "true",
        }
        with tempfile.TemporaryFile() as log:
            server = await asyncio.create_subprocess_exec(
                *[
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "app.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                    "--workers",
                    "1",
                    "--no-access-log",
                ],
                env=env,
                cwd=ROOT / "backend",
                stdout=log,
                stderr=log,
            )
            try:
                async with httpx.AsyncClient(base_url=base, timeout=12, trust_env=False) as client:
                    for _ in range(100):
                        if server.returncode is not None:
                            raise RuntimeError("Benchmark server stopped during startup")
                        try:
                            (await client.get("/api/health")).raise_for_status()
                            break
                        except httpx.ConnectError:
                            await asyncio.sleep(0.1)
                    else:
                        raise RuntimeError("Server startup timeout")
                    report = await run(client)
            finally:
                if server.returncode is None:
                    server.terminate()
                await asyncio.wait_for(server.wait(), timeout=20)
            log.seek(0)
            logs = log.read().lower()
            meta["server_log_counts"] = {
                key: logs.count(key.encode())
                for key in ("database is locked", "task was destroyed", "error:", "traceback")
            }
    output.write_text(json.dumps({"environment": meta, **report}, indent=2) + "\n")
    if (
        any(meta["server_log_counts"].values())
        or not report["warmup"]["ok"]
        or any(x["errors"] for x in report["load"])
        or any(not x["ok"] for x in report["chaos"] + report["actions"])
    ):
        raise SystemExit("One or more checks failed. Inspect the JSON evidence.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8023)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/benchmark.json")
    args = parser.parse_args()
    asyncio.run(main(args.port, args.output))
