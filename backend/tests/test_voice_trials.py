"""Exercise the real opt-in driver offline with ordered socket messages."""

import asyncio
import json
import runpy
from pathlib import Path

import pytest

driver = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/voice_trials.py"))
trial = driver["trial"]


class Socket:
    def __init__(self, *messages):
        self.messages = iter(messages)

    async def send(self, _):
        pass

    async def recv(self):
        event = next(self.messages)
        return event if isinstance(event, bytes) else json.dumps(event)


async def test_unexpected_interrupt_exits_before_timeout():
    ws = Socket(
        {"type": "audio_start", "generation": 3},
        b"partial",
        {"type": "interrupt_flush", "generation": 3, "source": "provider"},
    )
    result = await asyncio.wait_for(trial(ws, "payoff", "eligibility", {"payoff": b""}), 0.2)
    assert not result["pass"]
    assert result["error"] == "unexpected_interrupt" and result["source"] == "provider"


@pytest.mark.parametrize("replacement", [True, False])
async def test_only_the_replacement_generation_can_pass_interruption(replacement):
    ws = Socket(
        {"type": "status", "phase": "pending", "generation": 1},
        {"type": "audio_start", "generation": 1},
        b"old",
        {"type": "interrupt_flush", "generation": 1, "source": "provider"},
        {"type": "calculation", "kind": "failed_payments", "generation": 1},
        {"type": "turn_complete", "generation": 1, "grounding_warning": False},
        {"type": "calculation", "kind": "eligibility", "generation": 3},
        {"type": "audio_start", "generation": 3 if replacement else 1},
        b"new",
        {"type": "turn_complete", "generation": 3, "grounding_warning": False},
    )
    result = await trial(ws, "interrupt", "eligibility", {"history": b"", "interrupt": b""})
    assert result["pass"] is replacement
    assert result["cards"] == ["eligibility"]
    assert result["pcm_bytes"] == (3 if replacement else 0)


def test_acceptance_distinguishes_speed_reliability_and_missing_evidence():
    report = driver["report"]
    samples = []
    for i in range(5):
        samples.extend([{"call": i + 1}, {"setup_ms": 500}])
        for name, _, card in driver["QUESTIONS"]:
            row = {
                "trial": name,
                "pass": True,
                "cards": [card] if card else [],
                "asked_usd": not card,
                "correct_amount": True,
                "correct_strategy": True,
                "correct_followup": True,
                "interrupted": name == "interrupt",
                "replacement_sent": name == "interrupt",
                "first_pcm_ms": 1140,
                "grounding_warning": False,
                "pcm_bytes": 32,
            }
            if card:
                row["evidence_ms"] = 810
            if name == "interrupt":
                row["replacement_to_flush_ms"] = 180
            samples.append(row)
    assert all(report(samples)["gates"].values())
    samples[7]["cards"].append("failed_payments")
    assert report(samples)["verified"] == 49
    assert not report(samples)["gates"]["functional"]
    samples[7]["cards"].pop()
    samples[3]["cards"].insert(0, "payment_change")
    assert report(samples)["verified"] == 49
    samples[3]["cards"].pop(0)
    samples[2]["first_pcm_ms"] = 2400
    samples[3]["first_pcm_ms"] = 2700
    assert report(samples)["audio_p95_ms"] == 1140
    samples[4]["first_pcm_ms"] = 2100
    gates = report(samples)["gates"]
    assert gates["functional"] and not gates["audio_p95"]
    samples[2]["grounding_warning"] = True
    del samples[3]["evidence_ms"]
    gates = report(samples)["gates"]
    assert not gates["functional"] and not gates["evidence"]
    assert not report(samples[:-1])["gates"]["functional"]


async def test_assistant_cannot_pass_while_replacement_is_still_being_spoken():
    ws = Socket(
        {"type": "status", "phase": "pending", "generation": 1},
        {"type": "interrupt_flush", "generation": 1, "source": "provider"},
        {"type": "calculation", "kind": "eligibility", "generation": 3},
        {"type": "audio_start", "generation": 3},
        b"overlap",
        {"type": "turn_complete", "generation": 3, "grounding_warning": False},
    )
    result = await trial(ws, "interrupt", "eligibility", {"history": b"", "interrupt": bytes(640 * 5)})
    assert not result["pass"] and result["error"] == "replacement_overlap"


async def test_early_audio_cannot_satisfy_verified_response_timer():
    ws = Socket(
        {"type": "audio_start", "generation": 1},
        b"acknowledgment",
        {"type": "calculation", "kind": "eligibility", "generation": 1},
        {"type": "turn_complete", "generation": 1, "grounding_warning": False},
    )
    result = await trial(ws, "payoff", "eligibility", {"payoff": b""})
    assert not result["pass"] and result["before_evidence"]
