"""The local decoder serializes short overlaps without mixing calls."""

import asyncio
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace

import pytest

from app.voice import read_model


@pytest.fixture
def decoder(monkeypatch):
    entered, release = Event(), Event()

    seen = []

    class Stream:
        def accept_waveform(self, rate, samples):
            self.value = int(samples[0] * 32768)

    class Model:
        create_stream = Stream

        def decode_stream(self, stream):
            seen.append(stream.value)
            if stream.value == 1:
                entered.set()
                assert release.wait(3)
            stream.result = SimpleNamespace(text=str(stream.value))

    factory = SimpleNamespace(from_nemo_ctc=lambda **kw: Model())
    monkeypatch.setitem(sys.modules, "sherpa_onnx", SimpleNamespace(OfflineRecognizer=factory))
    monkeypatch.setattr(read_model, "installed", lambda: True)
    return read_model._load.__wrapped__(), entered, release, seen


def test_short_contention_uses_distinct_streams(decoder):
    recognize, entered, release, _ = decoder
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(recognize, b"\x01\x00")
        try:
            assert entered.wait(1)
            second = pool.submit(recognize, b"\x02\x00")
            with pytest.raises(TimeoutError):
                second.result(timeout=0.025)
        finally:
            release.set()
        assert first.result(timeout=1) == "1"
        assert second.result(timeout=1) == "2"


def test_stalled_decoder_defers_and_does_not_poison_next_call(decoder):
    recognize, entered, release, _ = decoder
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(recognize, b"\x01\x00")
        try:
            assert entered.wait(1)
            assert pool.submit(recognize, b"\x02\x00").result(timeout=1) == ""
        finally:
            release.set()
        assert first.result(timeout=1) == "1"
        assert recognize(b"\x03\x00") == "3"


async def test_discarded_prediction_skips_queued_inference(decoder):
    recognize, entered, release, seen = decoder
    waiting, done = Event(), Event()

    def queued(pcm):
        waiting.set()
        try:
            return recognize(pcm)
        finally:
            done.set()

    first = asyncio.create_task(read_model.predict(recognize, b"\x01\x00"))
    try:
        assert await asyncio.to_thread(entered.wait, 1)
        stale = asyncio.create_task(read_model.predict(queued, b"\x02\x00"))
        assert await asyncio.to_thread(waiting.wait, 1)
        stale.cancel()
        with pytest.raises(asyncio.CancelledError):
            await stale
    finally:
        release.set()
    assert await first == "1"
    assert await asyncio.to_thread(done.wait, 1)
    assert await read_model.predict(recognize, b"\x03\x00") == "3"
    assert seen == [1, 3]


async def test_three_predictions_can_use_existing_grace(decoder):
    recognize, entered, release, _ = decoder
    first = asyncio.create_task(read_model.predict(recognize, b"\x01\x00"))
    try:
        assert await asyncio.to_thread(entered.wait, 1)
        others = asyncio.gather(*(read_model.predict(recognize, bytes([n, 0])) for n in (2, 3)))
        await asyncio.sleep(0.28)
    finally:
        release.set()
    assert await first == "1"
    assert await others == ["2", "3"]
