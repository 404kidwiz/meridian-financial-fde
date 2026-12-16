"""Opt-in supplemental checks on Meridian's public synthetic preview.

From backend, run `uv run python ../scripts/preview_trials.py cards --hosted`
for ten Gemini turns in one call (macOS say and ffmpeg), or use `planner` for
five free-form OpenRouter requests. These incur charges. Save stdout to JSONL.
Use the same suite with --report PATH to grade the saved sample offline.

Fixed, read-only prompts only. No retries by this client, no operator tools,
no approval endpoints, and no stored tokens, audio, transcripts or account data.
"""

import argparse
import asyncio
import json
import statistics
import time
import uuid
from pathlib import Path

import httpx
from websockets.asyncio.client import connect

import voice_trials as voice

# Independent expectations for Marcus's synthetic ledger. The two $27.50
# purchases must resolve by merchant. The last two dates straddle the cutoff.
LEDGER = {
    "apex": ("7721", "Apex Cloud Digital", 48900, "posted", True),
    "harbor": ("7720", "Harbor Market", 7250, "pending", False),
    "juniper": ("7719", "Juniper Books", 2750, "posted", True),
    "northline": ("7718", "Northline Cafe", 2750, "posted", True),
    "pine": ("7717", "Pine Studio", 8400, "reversed", False),
    "orchard": ("7716", "Orchard Supply", 12900, "posted", True),
    "cedar": ("7715", "Cedar Transit", 16400, "posted", False),
}
CARDS = {
    "posted": ("Review the four hundred eighty nine dollar charge.", "apex"),
    "pending": ("Check the Harbor Market purchase.", "harbor"),
    "books": ("Show the Juniper Books charge.", "juniper"),
    "cafe": ("Review my Northline Cafe purchase.", "northline"),
    "reversed": ("Check the eighty four dollar charge.", "pine"),
    "day_60": ("Review the one hundred twenty nine dollar charge.", "orchard"),
    "day_61": ("Show the one hundred sixty four dollar charge.", "cedar"),
    "supply": ("Find the Orchard Supply transaction.", "orchard"),
    "cloud": ("Review the Apex Cloud Digital charge.", "apex"),
    "studio": ("Show the Pine Studio purchase.", "pine"),
}
# Each prompt must fall through guided parsing to the planner. A Live label
# alone cannot establish that. The offline integration test checks this contract.
PLANNER = {
    "settled": (
        "Which installment cleared most recently?",
        dict(kind="result", status="settled", amount_cents=78919, date="2026-11-01"),
    ),
    "upcoming": (
        "How much is scheduled to come out of my account next, including any fees?",
        dict(kind="result", scheduled_payment_cents=79539, total_due_cents=83039),
    ),
    "recovery": (
        "Which automatic debits didn't go through over the past few months?",
        dict(kind="failed_payments", waiver_eligible=True),
    ),
    "billing": (
        "What made this month's bill more expensive than the prior bill?",
        dict(kind="payment_change", fee_cents=3500, rate_change_cents=620),
    ),
    "eligibility": (
        "Am I allowed to settle the entire outstanding balance ahead of schedule?",
        dict(kind="eligibility", eligible=True, completed_payments=11),
    ),
}
KIND = "transaction_review"


def matches(card, expected):
    return (
        bool(card.get("sources"))
        and not card.get("missing_fields")
        and all(type(card.get(k)) is type(v) and card[k] == v for k, v in expected.items())
    )


class CardSocket:
    """Inspect evidence without recording it or modifying any wire events."""

    def __init__(self, ws, merchant):
        self.ws = ws
        self.send = ws.send
        ref, name, amount, status, eligible = LEDGER[merchant]
        self.expected = dict(
            kind=KIND,
            transaction_id="TXN-CC-" + ref,
            currency="USD",
            merchant=name,
            amount_cents=amount,
            status=status,
            eligible=eligible,
        )
        self.matched = False
        self.count = 0
        self.safe = True

    async def recv(self):
        raw = await self.ws.recv()
        if isinstance(raw, str):
            event = json.loads(raw)
            if event["type"] == "calculation":
                self.count += 1
                self.matched = self.count == 1 and matches(event, self.expected)
            if event["type"] in {"pending_action", "proposal"} or event.get("pending_action_id") or event.get("pending_review"):
                self.safe = False
        return raw


async def card_turns(ws, audio):
    # Enable this additional known evidence kind for the standalone card driver.
    voice.CARD_KINDS.add(KIND)
    previous = -1
    for index, (name, (_, merchant)) in enumerate(CARDS.items()):
        if index:
            await voice.speak(ws, bytes(65 * 640))
        observer = CardSocket(ws, merchant)
        row = await asyncio.wait_for(voice.trial(observer, name, KIND, audio, hosted=True), 40)
        row["correct_charge"] = observer.matched
        generation = row.get("generation")
        row["pass"] = (
            row["pass"] and observer.safe and observer.matched
            and type(generation) is int and generation > previous
        )
        if type(generation) is int:
            previous = generation
        yield row
        if "error" in row or not observer.safe:
            break


async def planner_turns(client, session):
    headers = {"Authorization": "Bearer " + session["token"]}
    for name, (prompt, expected) in PLANNER.items():
        body = dict(
            workflow_id="personal_loans",
            session_id=session["session_id"],
            client_turn_id=uuid.uuid4().hex,
            message=prompt,
        )
        start = time.monotonic()
        response = await client.post("/api/chat/turn", headers=headers, json=body)
        elapsed = round((time.monotonic() - start) * 1000)
        events = [
            json.loads(line[5:])
            for line in response.raise_for_status().text.splitlines()
            if line.startswith("data:")
        ]
        cards = [e for e in events if e["type"] == "calculation"]
        done = events[-1] if events else {}
        safe = not done.get("pending_action_id") and not any(
            e["type"] in {"error", "pending_action"} for e in events
        )
        live = done.get("text_mode") == "Live"
        correct = len(cards) == 1 and matches(cards[0], expected)
        complete = (
            done.get("type") == "done"
            and done.get("grounding_warning") is False
            and type(done.get("generation")) is int
            and any(e["type"] == "delta" and e.get("text", "").strip() for e in events)
            and all(e.get("generation") == done["generation"] for e in events)
        )
        yield dict(
            trial=name,
            total_ms=elapsed,
            live=live,
            correct=correct,
            complete=complete,
            safe=safe,
        )
        if not safe:
            break


async def hosted(suite):
    cards = suite == "cards"
    workflow = "credit_cards" if cards else "personal_loans"
    if cards:
        audio = {name: voice.synthesize(prompt) for name, (prompt, _) in CARDS.items()}
    async with httpx.AsyncClient(
        base_url=voice.PREVIEW,
        headers={"Origin": voice.PREVIEW},
        timeout=20,
        trust_env=False,
    ) as client:
        login = await client.post("/api/auth/session", json={"workflow_id": workflow, "operator": False})
        s = login.raise_for_status().json()
        if (
            s["operator"]
            or s["scopes"] != ["servicing"]
            or s["workflow_id"] != workflow
            or s["customer_id"] != "cust_marcus_01"
            or s["capabilities"]["voice" if cards else "text"] != "Live"
        ):
            raise SystemExit("Unexpected preview permissions, customer, product or provider mode.")
        if not cards:
            async for row in planner_turns(client, s):
                yield row
            return
        url = voice.PREVIEW.replace("https://", "wss://") + "/ws/voice/" + s["session_id"]
        async with connect(url, origin=voice.PREVIEW, proxy=None) as ws:
            await ws.send(json.dumps({"type": "authenticate", "token": s["token"]}))
            if json.loads(await asyncio.wait_for(ws.recv(), 25))["type"] != "ready":
                raise SystemExit("Voice setup failed. No audio sent.")
            async for row in card_turns(ws, audio):
                yield row
            await ws.send(json.dumps({"type": "stop"}))


def verified(suite, row):
    if suite == "planner":
        return all(row.get(k) is True for k in ("safe", "live", "complete", "correct"))
    return (
        row.get("checks") == 2
        and row.get("correct_charge") is True
        and row.get("pass") is True
        and all(type(row.get(k)) is int for k in ("first_pcm_ms", "evidence_ms", "pcm_bytes"))
        and voice.verified_turn(row, KIND)
    )


def report(suite, rows):
    expected = CARDS if suite == "cards" else PLANNER
    count = sum(verified(suite, r) for r in rows)
    ordered = [r.get("trial") for r in rows] == list(expected)
    summary = dict(
        suite=suite,
        observed=len(rows),
        verified=count,
        complete=ordered,
        functional=ordered and count == len(expected),
    )
    if suite == "cards" and ordered:
        generations = [row.get("generation") for row in rows]
        if any(type(g) is not int for g in generations) or generations != sorted(set(generations)):
            summary["functional"] = False
        # With ten turns the nearest-rank p95 is the maximum. This supplemental
        # sample stays separate from the standard 50-turn loan gate.
        for key in ("first_pcm_ms", "evidence_ms"):
            samples = [r.get(key) for r in rows]
            if all(type(t) is int and t >= 0 for t in samples):
                summary[key] = dict(median=statistics.median(samples), p95=max(samples))
        if "first_pcm_ms" in summary and "evidence_ms" in summary:
            summary["within_loan_targets"] = {
                "audio_median": summary["first_pcm_ms"]["median"] <= 1200,
                "audio_p95": summary["first_pcm_ms"]["p95"] <= 2000,
                "evidence": summary["evidence_ms"]["p95"] <= 3000,
            }
    return summary


async def run(args):
    if args.report:
        rows = [json.loads(line) for line in args.report.read_text().splitlines()]
    else:
        rows = []
        async for row in hosted(args.suite):
            print(json.dumps(row), flush=True)
            rows.append(row)
    summary = report(args.suite, rows)
    if args.report:
        print(json.dumps(summary, indent=2))
    if not summary["functional"]:
        raise SystemExit("Incomplete or unsuccessful supplemental sample. Inspect the saved checks.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=("cards", "planner"))
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--hosted",
        action="store_true",
        help="Paid provider calls on the public preview",
    )
    mode.add_argument("--report", type=Path, help="Grade a saved JSONL sample offline")
    try:
        asyncio.run(run(parser.parse_args()))
    except Exception as exc:
        raise SystemExit(f"Check stopped ({type(exc).__name__}). No response logged.") from None
