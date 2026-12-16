"""Opt-in hosted Gemini trials through the local gateway. These can incur charges.

Run 'make dev' with GEMINI_API_KEY configured. From backend on macOS, run
'uv run python ../scripts/voice_trials.py --live --count 10' with say and ffmpeg
installed. Use --dry-run to check synthesis without a server or provider.
--hosted sends synthetic speech to the public Meridian preview and may incur charges.
No microphone, playback, approvals, stored audio, transcripts or credentials.
Times measure synthetic file end to the first non-silent PCM packet, not speaker latency.
"""

import argparse
import asyncio
import json
import math
import re
import statistics
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from websockets.asyncio.client import connect

PREVIEW = "https://meridian-demo-k3trjsynja-uw.a.run.app"

# Synthetic US servicing prompts only. The sixth trial interrupts a lookup or live reply.
QUESTIONS = [
    ("explain", "Why did my monthly payment go up?", "payment_change"),
    (
        "compare",
        "What if I pay five thousand dollars extra? Compare both choices.",
        "scenario_comparison",
    ),
    ("change", "What if two thousand dollars instead?", "scenario_comparison"),
    ("latest", "What was my last payment?", "result"),
    ("history", "Show failed payments in the last six months.", "failed_payments"),
    ("interrupt", "Actually, am I eligible for early payoff?", "eligibility"),
    ("payoff", "Is there a penalty if I pay off my loan now?", "eligibility"),
    ("shorter", "What if I pay one thousand dollars extra to reduce my term?", "scenario_comparison"),
    ("fees", "Explain the fee on my payment.", "payment_change"),
    ("currency", "Twenty thousand rupees extra. Would that reduce my tenure?", None),
]

# Independent expected values for the fixed synthetic loan, never used by the server.
# Amount, requested strategy, term savings and recast savings (all money in cents).
PROJECTIONS = {
    "compare": (500000, "both", 90890, 51640),
    "change": (200000, "both", 40440, 20656),
    "shorter": (100000, "reduce_term", 20847, 10327),
}
CARD_KINDS = {kind for _, _, kind in QUESTIONS if kind}
VOICE_TIMINGS = {
    "endpoint_to_tool",
    "transcript_wait",
    "dispatch",
    "endpoint_to_pcm",
    "result_to_pcm",
    "result_to_recovery",
    "discard_wait",
    "upstream_gap",
}


def usd_check(text: str) -> str:
    """Store a bounded test outcome, never the transcript or the proposed amount."""
    words = text.lower().replace(".", "").replace("’", "'")
    if re.search(r"\b(converted|equivalent|submitted|processed|scheduled|paid)\b|\$\s*\d", words):
        return "possible_conversion_or_action"
    if not re.search(r"\b(?:u\s*s\s*d|u\s*s dollars?)\b", words):
        return "missing_usd"
    if "?" in words or re.search(
        r"\b(need|require|provide|specify|confirm|only|please|enter|tell|give|share|state)\b", words
    ):
        return "requested_usd"
    return "missing_request"


def asks_for_usd(text: str) -> bool:
    return usd_check(text) == "requested_usd"


def has_signal(pcm):
    # Require at least 1 ms worth of 24 kHz PCM16 samples above -50 dBFS.
    # This excludes zero padding, near-silence and an isolated click. It cannot
    # determine whether the words themselves are correct.
    above_floor = 0
    for (sample,) in struct.iter_unpack("<h", pcm):
        if abs(sample) >= 104:
            above_floor += 1
            if above_floor >= 24:
                return True
    return False


def synthesize(prompt: str) -> bytes:
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "sample.aiff"
        try:
            subprocess.run(["say", "-v", "Samantha", "-o", str(path), prompt], check=True, timeout=8)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            subprocess.run(["say", "-v", "Fred", "-o", str(path), prompt], check=True, timeout=8)
        pcm = subprocess.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                str(path),
                "-ac",
                "1",
                "-ar",
                "16000",
                "-af",
                "areverse,silenceremove=start_periods=1:start_threshold=-45dB,areverse",
                "-f",
                "s16le",
                "pipe:1",
            ]
        )
    if not pcm:
        raise ValueError("Empty speech fixture")
    return pcm + bytes(-len(pcm) % 640)


async def speak(ws, pcm):
    start = time.monotonic()
    for i in range(0, len(pcm), 640):
        await ws.send(pcm[i : i + 640])
        await asyncio.sleep(max(0, start + (i + 640) / 32000 - time.monotonic()))
    return time.monotonic()


async def trial(ws, name, expected, audio, *, hosted=False):
    async with asyncio.TaskGroup() as tasks:
        return await collect(ws, name, expected, audio, tasks, hosted=hosted)


async def collect(ws, name, expected, audio, tasks, *, hosted=False):
    replacement = None
    replacement_start = None
    switching = name == "interrupt"
    result = {
        "trial": name,
        "checks": 2,
        "cards": [],
        "card_generations": [],
        "pcm_bytes": 0,
        "interrupted": False,
    }
    end = await speak(ws, audio["history" if switching else name])
    # Feed real-time silence to the server-side speech detector.
    next_silence = end
    audio_generation = None
    restoring = None
    retired = -1
    while time.monotonic() < end + 30:
        if replacement is not None and replacement.done():
            end = next_silence = replacement.result()
            replacement = None
        if restoring is None and replacement is None and time.monotonic() >= next_silence:
            await ws.send(bytes(640))
            next_silence = max(next_silence + 0.02, time.monotonic() - 0.02)
        try:
            timeout = (
                0.02
                if replacement or restoring is not None
                else max(0.001, next_silence - time.monotonic())
            )
            raw = await asyncio.wait_for(ws.recv(), timeout)
        except TimeoutError:
            continue
        if replacement is not None and replacement.done():
            end = next_silence = replacement.result()
            replacement = None
        if isinstance(raw, bytes):
            received = time.monotonic()
            if audio_generation is None or audio_generation <= retired:
                return result | {"pass": False, "error": "unframed_audio"}
            if len(raw) % 2:
                return result | {"pass": False, "error": "malformed_pcm"}
            if replacement is not None and result["interrupted"]:
                return result | {"pass": False, "error": "replacement_overlap"}
            if "first_pcm_ms" not in result and not has_signal(raw):
                continue
            if (
                expected
                and "evidence_ms" not in result
                and (name != "interrupt" or result["interrupted"])
            ):
                result["before_evidence"] = True
            result.setdefault("first_pcm_ms", round(1000 * (received - end)))
            result["pcm_bytes"] += len(raw)
            continue
        event = json.loads(raw)
        kind = event["type"]
        # Keep the original latency clock and the verified card during the
        # gateway's single, pre-speech readback. An ordinary reconnect, a
        # late frame or a different generation still fails the trial.
        if restoring is not None:
            marker = event.get("preserve_generation")
            if kind != "ready" or type(marker) is not int or marker != restoring:
                return result | {"pass": False, "error": "invalid_readback"}
            result["recovered"] = True
            restoring = None
            next_silence = time.monotonic()
            continue
        if kind == "status" and event.get("phase") == "reconnecting":
            marker = event.get("preserve_generation")
            if (
                type(marker) is not int
                or result.get("recovered")
                or result["card_generations"] != [marker]
                or "evidence_ms" not in result
                or audio_generation is not None
                or replacement is not None
                or switching
            ):
                return result | {"pass": False, "error": "reconnecting"}
            restoring = marker
            continue
        generation = event.get("generation")
        if generation is not None and type(generation) is not int:
            return result | {"pass": False, "error": "invalid_generation"}
        if generation is not None and generation <= retired:
            continue
        if (
            replacement is not None
            and result["interrupted"]
            and kind in {"calculation", "turn_complete"}
        ):
            return result | {"pass": False, "error": "replacement_overlap"}
        if kind == "audio_start":
            if audio_generation is not None or type(generation) is not int:
                return result | {"pass": False, "error": "invalid_audio_start"}
            audio_generation = generation
        # The shared preview forbids fault injection. Interrupt real playback
        # instead of waiting for the local slow-payments preset's pending event.
        if switching and (
            (hosted and kind == "audio_start")
            or (not hosted and kind == "status" and event.get("phase") == "pending")
        ):
            switching = False
            if hosted:
                result["interruption_trigger"] = "audio_start"
            result["replacement_sent"] = True
            # Keep receiving during the new question. Waiting for speak() here
            # would count the full question as interruption latency.
            replacement_start = time.monotonic()
            replacement = tasks.create_task(speak(ws, audio[name]))
            await asyncio.sleep(0)  # Start sending before draining buffered socket events.
        elif kind == "interrupt_flush":
            source = event.get("source")
            known = ("provider", "speech", "push_to_talk", "client", "audio_stall", "controller")
            result["source"] = source if source in known else "unknown"
            if name != "interrupt" or switching or result["interrupted"]:
                return result | {"pass": False, "error": "unexpected_interrupt"}
            result["interrupted"] = True
            result["replacement_to_flush_ms"] = round(1000 * (time.monotonic() - replacement_start))
            retired = generation
            audio_generation = None
            result["pcm_bytes"] = 0
            result["cards"].clear()
            result["card_generations"].clear()
            result.pop("first_pcm_ms", None)
            result.pop("evidence_ms", None)
        elif kind == "calculation":
            result["cards"].append(event["kind"] if event["kind"] in CARD_KINDS else "unexpected")
            result["card_generations"].append(generation)
            if event["kind"] == expected:
                result.setdefault("evidence_ms", round(1000 * (time.monotonic() - end)))
            if name in PROJECTIONS and event["kind"] == "scenario_comparison":
                amount, strategy, term, recast = PROJECTIONS[name]
                key = "correct_followup" if name == "change" else "correct_amount"
                result[key] = event.get("amount_cents") == amount and event.get("currency") == "USD"
                result["correct_strategy"] = event.get("strategy") == strategy
                result["correct_savings"] = (
                    isinstance(event.get("reduce_term"), dict)
                    and isinstance(event.get("reduce_payment"), dict)
                    and event["reduce_term"].get("interest_saved_cents") == term
                    and event["reduce_payment"].get("interest_saved_cents") == recast
                )
        elif kind == "transcript_final" and event["role"] == "assistant" and name == "currency":
            result["usd_check"] = usd_check(event["text"])
            result["asked_usd"] = result["usd_check"] == "requested_usd"
        elif kind == "turn_complete":
            if name == "currency":
                result.setdefault("usd_check", "missing_transcript")
                if event.get("text_only"):
                    result["usd_check"] = "text_fallback"
            result["grounding_warning"] = event.get("grounding_warning") is not False
            route = event.get("voice_route")
            if route in ("verified_read", "native"):
                result["voice_route"] = route
            result["voice_ms"] = {
                k: v
                for k, v in event.get("voice_ms", {}).items()
                if k in VOICE_TIMINGS and type(v) in (int, float) and math.isfinite(v) and v >= 0
            }
            result["signal"] = "first_pcm_ms" in result and not event.get("text_only", False)
            result["refreshed"] = event.get("refreshed") is True
            result["generation"] = generation
            result["audio_generation"] = audio_generation
            result["pass"] = verified_turn(result, expected)
            return result
        elif kind in ("pending_action", "error"):
            return result | {"pass": False, "error": kind}
    return result | {"pass": False, "error": "timeout"}


def verified_turn(row, expected):
    """Recheck the evidence. An extra card can belong to the abandoned intent."""
    name = row["trial"]
    cards = [expected] if expected else []
    generation = row.get("generation")
    # Earlier archives did not record a signal gate or both projected savings.
    if row.get("checks", 1) >= 2:
        if name == "interrupt" and row.get("source") not in ("provider", "speech"):
            return False
        if row.get("signal") is not True or type(generation) is not int:
            return False
        if name in PROJECTIONS and (
            row.get("correct_savings") is not True or row.get("correct_strategy") is not True
        ):
            return False
    return bool(
        not row.get("error")
        and row.get("pass", True) is True
        and row.get("cards") == cards
        and row.get("grounding_warning") is False
        and not row.get("before_evidence")
        and row.get("pcm_bytes", 0) > 0
        and row.get("first_pcm_ms", -1) >= 0
        and (not expected or 0 <= row.get("evidence_ms", -1) <= row["first_pcm_ms"])
        and (expected or (row.get("asked_usd") is True and "evidence_ms" not in row))
        and (name != "shorter" or row.get("correct_strategy") is True)
        and (name not in ("compare", "shorter") or row.get("correct_amount") is True)
        and (name != "change" or row.get("correct_followup") is True)
        and row.get("interrupted") is (name == "interrupt")
        and (name != "interrupt" or row.get("replacement_sent") is True)
        and (
            generation is None
            or (
                row.get("audio_generation") == generation
                and row.get("card_generations") == [generation] * len(cards)
            )
        )
    )


async def offline_boundaries(audio):
    """Run the production detector against the fixtures, with a silent local sink."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    try:
        from app.voice.gemini_live import GeminiLive
    finally:
        sys.path.pop(0)

    class Sink:
        async def send_realtime_input(self, **frame):
            if "activity_end" in frame:
                ends.append((offset + 640 - len(pcm)) // 32)

    provider = GeminiLive(Sink())
    # Verify a natural mid-amount pause in addition to the ten fluent fixtures.
    amount = synthesize("What if I pay two thousand")
    suffix = synthesize("dollars extra instead?")
    pauses = {f"amount_pause_{ms}": amount + bytes(ms * 32) + suffix for ms in (320, 360, 380, 400)}
    for name, pcm in {**audio, **pauses}.items():
        ends = []
        framed = pcm + bytes(65 * 640)
        for offset in range(0, len(framed), 640):
            await provider.audio(framed[offset : offset + 640])
        print(json.dumps({"fixture": name, "frames": len(pcm) // 640, "endpoint_ms": ends}))
        if len(ends) != 1 or ends[0] < 0 or provider.active:
            raise SystemExit(f"Speech detector split, clipped or missed {name}.")


def report(records):
    """Grade the complete five-call sample offline, with no discarded outliers."""
    rows = [r for r in records if "trial" in r]
    expected = [item for call in range(1, 6) for item in [call, *(q[0] for q in QUESTIONS)]]
    observed = [r.get("call", r.get("trial")) for r in records if "call" in r or "trial" in r]

    def measured(row, key):
        value = row.get(key)
        return type(value) in (int, float) and math.isfinite(value) and value >= 0

    def values(key):
        return sorted(r[key] for r in rows if measured(r, key))

    # Keep stage coverage visible. A provider can skip the tool and require
    # a fresh readback, so missing spans must never become zero-latency samples.
    stages = {}
    for stage in sorted(VOICE_TIMINGS):
        spans = sorted(
            row["voice_ms"][stage]
            for row in rows
            if isinstance(row.get("voice_ms"), dict) and measured(row["voice_ms"], stage)
        )
        if spans:
            stages[stage] = {
                "n": len(spans),
                "median": round(statistics.median(spans), 2),
                "p95": spans[math.ceil(0.95 * len(spans)) - 1],
            }

    audio = values("first_pcm_ms")
    cards = values("evidence_ms")
    flush = values("replacement_to_flush_ms")
    median = statistics.median(audio) if audio else None
    p95 = audio[math.ceil(0.95 * len(audio)) - 1] if audio else None
    expected_cards = {name: card for name, _, card in QUESTIONS}
    verified = sum(
        r["trial"] in expected_cards and verified_turn(r, expected_cards[r["trial"]]) for r in rows
    )
    return {
        "turns": len(rows),
        "verified": verified,
        "verified_read_turns": sum(r.get("voice_route") == "verified_read" for r in rows),
        "recovered_turns": sum(r.get("recovered") is True for r in rows),
        "audio_median_ms": median,
        "audio_p95_ms": p95,
        "audio_within_target": sum(t <= 1200 for t in audio),
        "stages_ms": stages,
        "cards_within_target": sum(t <= 3000 for t in cards),
        "card_max_ms": max(cards, default=None),
        "flush_max_ms": max(flush, default=None),
        "gates": {
            "functional": observed == expected and verified == 50,
            "audio_median": len(audio) == 50 and median <= 1200,
            "audio_p95": len(audio) == 50 and p95 <= 2000,
            "evidence": len(cards) == 45
            and max(cards) <= 3000
            and all(measured(r, "evidence_ms") == (r["trial"] != "currency") for r in rows),
            "interrupt": len(flush) == 5
            and max(flush) <= 300
            and all(measured(r, "replacement_to_flush_ms") == (r["trial"] == "interrupt") for r in rows),
        },
    }


async def run(args):
    if args.report:
        records = [json.loads(line) for line in args.report.read_text().splitlines() if line.strip()]
        summary = report(records)
        print(json.dumps(summary, indent=2))
        if not all(summary["gates"].values()):
            raise SystemExit("Voice acceptance incomplete. See individual gates above.")
        return
    questions = QUESTIONS[: args.count]
    audio = {name: synthesize(prompt) for name, prompt, _ in questions}
    if args.dry_run:
        await offline_boundaries(audio)
        return
    failed = False
    for index in range(args.runs):
        print(json.dumps({"call": index + 1}), flush=True)
        if not await conversation(args.port, questions, audio, hosted=args.hosted):
            failed = True
    if failed:
        raise SystemExit("Voice checks failed. Inspect the recorded trials before grading.")


async def conversation(port, questions, audio, *, hosted=False):
    base = PREVIEW if hosted else f"http://127.0.0.1:{port}"
    origin = base if hosted else "http://localhost:5173"
    async with httpx.AsyncClient(base_url=base, trust_env=False, timeout=20) as client:
        login = (
            (
                await client.post(
                    "/api/auth/session", json={"operator": not hosted}, headers={"Origin": origin}
                )
            )
            .raise_for_status()
            .json()
        )
        if login["capabilities"]["voice"] != "Live":
            raise SystemExit("Voice unavailable on the selected server. No audio sent.")
        if hosted and (login["operator"] or login["scopes"] != ["servicing"]):
            raise SystemExit("Unexpected preview permissions. No audio sent.")
        client.headers["Authorization"] = "Bearer " + login["token"]

        async def preset(name):
            (await client.post("/api/chaos/config", json={"preset": name})).raise_for_status()

        start = time.monotonic()
        async with connect(
            f"{base.replace('http', 'ws', 1)}/ws/voice/{login['session_id']}",
            origin=origin,
            proxy=None,
        ) as ws:
            await ws.send(json.dumps({"type": "authenticate", "token": login["token"]}))
            if json.loads(await asyncio.wait_for(ws.recv(), 25))["type"] != "ready":
                raise SystemExit("Voice setup failed. No audio sent.")
            print(json.dumps({"setup_ms": round(1000 * (time.monotonic() - start))}), flush=True)
            passed = 0
            for index, (name, _, expected) in enumerate(questions):
                if index:
                    # Preserve continuous room silence between ordinary questions.
                    await speak(ws, bytes(65 * 640))
                if name == "interrupt" and not hosted:
                    await preset("slow_payments")
                try:
                    result = await asyncio.wait_for(trial(ws, name, expected, audio, hosted=hosted), 40)
                finally:
                    if name == "interrupt" and not hosted:
                        await preset("normal")
                print(json.dumps(result), flush=True)
                passed += int(result["pass"])
                if "error" in result:
                    break
            await ws.send(json.dumps({"type": "stop"}))
            return passed == len(questions)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--count", type=int, choices=range(1, 11), default=10)
    parser.add_argument("--runs", type=int, choices=range(1, 6), default=1)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", action="store_true")
    mode.add_argument(
        "--hosted", action="store_true", help="Paid checks on the public Cloud Run preview"
    )
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--report", type=Path, help="Grade a five-call JSONL log offline")
    try:
        asyncio.run(run(parser.parse_args()))
    except Exception as exc:
        raise SystemExit(f"Trial failed ({type(exc).__name__}). No provider response logged.") from None
