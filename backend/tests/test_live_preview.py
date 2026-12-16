"""Offline checks for the optional, credential-free hosted CI driver."""

import json
import logging
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
try:
    import live_preview as smoke
finally:
    sys.path.pop(0)


@pytest.fixture
def samples(monkeypatch):
    suites = {}
    for suite in smoke.SUITES:
        path = ROOT / "docs" / f"{suite}-cloud-run-restored-2026-12-16.jsonl"
        suites[suite] = [json.loads(line) for line in path.read_text().splitlines()]

    async def hosted(suite):
        for row in suites[suite]:
            yield row

    monkeypatch.setattr(smoke.probes, "hosted", hosted)
    return suites


async def test_live_summary_only_includes_aggregate_checks_and_numeric_timings(samples, capsys):
    samples["cards"][0]["transcript"] = "PRIVATE"
    assert await smoke.check()
    out = capsys.readouterr().out
    assert "10/10 verified" in out and "5/5 verified" in out
    assert "PRIVATE" not in out and "first_pcm_ms" in out and "total_ms" in out


@pytest.mark.parametrize("fault", ["incomplete", "wrong_card", "fallback", "unsafe"])
async def test_live_summary_fails_closed(samples, fault):
    if fault == "incomplete":
        samples["cards"].pop()
    elif fault == "wrong_card":
        samples["cards"][0]["correct_charge"] = False
    elif fault == "fallback":
        samples["planner"][0]["live"] = False
    else:
        samples["planner"][0]["safe"] = False
    assert not await smoke.check()


async def test_no_raw_exception_or_untrusted_timing_in_summary(samples, capsys, monkeypatch):
    monkeypatch.setattr(logging, "disable", lambda _: None)
    samples["planner"][0]["total_ms"] = "PRIVATE"
    assert not await smoke.run()
    monkeypatch.setattr(smoke.probes.voice, "PREVIEW", "https://invalid.example/PRIVATE")
    assert not await smoke.run()
    captured = capsys.readouterr()
    assert "PRIVATE" not in captured.out + captured.err
