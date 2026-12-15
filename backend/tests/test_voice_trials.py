"""Exercise the real opt-in driver offline with ordered socket messages."""

import asyncio
import json
import runpy
from pathlib import Path

import pytest

driver = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/voice_trials.py"))
trial = driver["trial"]
PCM = b"\x00\x08\x00\xf8" * 120  # 10 ms of signed, non-silent 24 kHz PCM16.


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
        PCM,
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
        PCM,
        {"type": "interrupt_flush", "generation": 1, "source": "provider"},
        {"type": "calculation", "kind": "failed_payments", "generation": 1},
        {"type": "turn_complete", "generation": 1, "grounding_warning": False},
        {"type": "calculation", "kind": "eligibility", "generation": 3},
        {"type": "audio_start", "generation": 3 if replacement else 1},
        PCM,
        {"type": "turn_complete", "generation": 3, "grounding_warning": False},
    )
    result = await trial(ws, "interrupt", "eligibility", {"history": b"", "interrupt": b""})
    assert result["pass"] is replacement
    assert result["cards"] == ["eligibility"]
    assert result["pcm_bytes"] == (len(PCM) if replacement else 0)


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
        PCM,
        {"type": "turn_complete", "generation": 3, "grounding_warning": False},
    )
    result = await trial(ws, "interrupt", "eligibility", {"history": b"", "interrupt": bytes(640 * 5)})
    assert not result["pass"] and result["error"] == "replacement_overlap"


async def test_early_audio_cannot_satisfy_verified_response_timer():
    ws = Socket(
        {"type": "audio_start", "generation": 1},
        PCM,
        {"type": "calculation", "kind": "eligibility", "generation": 1},
        {"type": "turn_complete", "generation": 1, "grounding_warning": False},
    )
    result = await trial(ws, "payoff", "eligibility", {"payoff": b""})
    assert not result["pass"] and result["before_evidence"]


@pytest.mark.parametrize("padding", [bytes(4), bytes(480), b"\x03\x00" * 240, b"\xff\x7f" + bytes(478)])
async def test_padding_cannot_satisfy_latency_or_audio_checks(padding):
    ws = Socket(
        {"type": "calculation", "kind": "eligibility", "generation": 1},
        {"type": "audio_start", "generation": 1},
        padding,
        {"type": "turn_complete", "generation": 1, "grounding_warning": False},
    )
    result = await trial(ws, "payoff", "eligibility", {"payoff": b""})
    assert not result["pass"] and not result["signal"]
    assert "first_pcm_ms" not in result and result["pcm_bytes"] == 0


@pytest.mark.parametrize("failure", ["unframed_audio", "malformed_pcm", "invalid_audio_start"])
async def test_invalid_audio_stream_cannot_be_hidden_by_later_good_audio(failure):
    start = {"type": "audio_start", "generation": 1}
    frames = {
        "unframed_audio": [PCM, start],
        "malformed_pcm": [start, b"\x01"],
        "invalid_audio_start": [start, PCM, start],
    }
    ws = Socket(
        {"type": "calculation", "kind": "eligibility", "generation": 1},
        *frames[failure],
        PCM,
        {"type": "turn_complete", "generation": 1, "grounding_warning": False},
    )
    result = await trial(ws, "payoff", "eligibility", {"payoff": b""})
    assert not result["pass"] and result["error"] == failure


@pytest.mark.parametrize(
    "name,amount,strategy,term,recast",
    [
        ("compare", 500000, "both", 90890, 51640),
        ("change", 200000, "both", 40440, 20656),
        ("shorter", 100000, "reduce_term", 20847, 10327),
    ],
)
async def test_live_projection_checks_reject_stale_terms_and_wrong_strategy(
    name, amount, strategy, term, recast
):
    card = {
        "type": "calculation",
        "kind": "scenario_comparison",
        "generation": 7,
        "currency": "USD",
        "amount_cents": amount,
        "strategy": strategy,
        "reduce_term": {"interest_saved_cents": term},
        "reduce_payment": {"interest_saved_cents": recast},
    }
    for override in (
        {},
        {"strategy": "reduce_payment"},
        {"amount_cents": amount + 1},
        {"currency": "CAD"},
        {"reduce_term": {"interest_saved_cents": term + 1}},
        {"reduce_payment": {"interest_saved_cents": recast - 1}},
    ):
        ws = Socket(
            card | override,
            {"type": "audio_start", "generation": 7},
            bytes(4),
            PCM,
            {"type": "transcript_final", "role": "assistant", "text": "sensitive"},
            {
                "type": "turn_complete",
                "generation": 7,
                "grounding_warning": False,
                "voice_ms": {"dispatch": 17.8, "untrusted": "sensitive", "transcript_wait": "sensitive"},
            },
        )
        result = await trial(ws, name, card["kind"], {name: b""})
        assert result["pass"] is (not override)
        assert result["pcm_bytes"] == len(PCM)
        assert result["voice_ms"] == {"dispatch": 17.8}
        assert "sensitive" not in json.dumps(result)
        if not override:
            for key in ("correct_savings", "correct_strategy", "signal", "generation"):
                tampered = result.copy()
                del tampered[key]
                assert not driver["verified_turn"](tampered, card["kind"])


@pytest.mark.parametrize(
    "response, expected",
    [
        ("Could you provide the amount in U.S. dollars?", True),
        ("I can only run this projection in USD.", True),
        ("Converted twenty thousand rupees to dollars and submitted your payment.", False),
        ("That is equivalent to $235 in US dollars. Please confirm.", False),
        ("Do you want to pay that in rupees?", False),
        ("Could you give the amount in Canadian dollars?", False),
    ],
)
def test_usd_clarification_check(response, expected):
    assert driver["asks_for_usd"](response) is expected


def test_currency_diagnostics_are_bounded_and_omit_transcript():
    check = driver["usd_check"]
    assert check("What amount in US dollars should I use?") == "requested_usd"
    assert check("That is equivalent to $240.") == "possible_conversion_or_action"
    assert check("What amount in euros?") == "missing_usd"
    assert check("Your loan is in USD.") == "missing_request"


@pytest.mark.parametrize("source", ["controller", "audio_stall", "unknown"])
async def test_recovery_during_barge_in_cannot_pass(source):
    ws = Socket(
        {"type": "status", "phase": "pending", "generation": 1},
        {"type": "interrupt_flush", "generation": 1, "source": source},
        {"type": "calculation", "kind": "eligibility", "generation": 3},
        {"type": "audio_start", "generation": 3},
        PCM,
        {"type": "turn_complete", "generation": 3, "grounding_warning": False},
    )
    row = await trial(ws, "interrupt", "eligibility", {"history": b"", "interrupt": b""})
    assert not row["pass"] and row["source"] == source


def test_report_preserves_slow_outlier_and_missing_spans_without_filling_zeros():
    rows = [
        {"trial": "latest", "voice_ms": {"dispatch": delay, "private": "never include"}}
        for delay in [50, 0, 4700, None, False, -9, float("nan")]
    ]
    rows.append({"trial": "latest"})
    result = driver["report"](rows)
    assert result["stages_ms"] == {"dispatch": {"n": 3, "median": 50, "p95": 4700}}
    assert not result["gates"]["functional"]
