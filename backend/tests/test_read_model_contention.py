"""The local decoder serializes short overlaps without mixing calls."""

import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace

import pytest

from app.voice import read_model


@pytest.fixture
def decoder(monkeypatch):
    entered, release = Event(), Event()

    class Stream:
        def accept_waveform(self, rate, samples):
            self.value = int(samples[0] * 32768)

    class Model:
        create_stream = Stream

        def decode_stream(self, stream):
            if stream.value == 1:
                entered.set()
                assert release.wait(3)
            stream.result = SimpleNamespace(text=str(stream.value))

    factory = SimpleNamespace(from_nemo_ctc=lambda **kw: Model())
    monkeypatch.setitem(sys.modules, "sherpa_onnx", SimpleNamespace(OfflineRecognizer=factory))
    monkeypatch.setattr(read_model, "installed", lambda: True)
    return read_model._load.__wrapped__(), entered, release


def test_short_contention_uses_distinct_streams(decoder):
    recognize, entered, release = decoder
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
    recognize, entered, release = decoder
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(recognize, b"\x01\x00")
        try:
            assert entered.wait(1)
            assert pool.submit(recognize, b"\x02\x00").result(timeout=1) == ""
        finally:
            release.set()
        assert first.result(timeout=1) == "1"
        assert recognize(b"\x03\x00") == "3"
