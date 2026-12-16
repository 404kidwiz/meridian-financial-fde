"""Install or open the pinned, local English recognizer. Never download during a call."""

import asyncio
import hashlib
import logging
import os
import shutil
import tarfile
import tempfile
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path
from threading import Event, Lock
from time import monotonic
from urllib.request import urlopen

NAME = "sherpa-onnx-nemo-fast-conformer-ctc-en-24500-int8"
URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/{NAME}.tar.bz2"
DIGEST = "b09553b0f4cbb0717bbad2f2b996641f63e1482bd5e4ffa4443da7cf36ab0b8e"
FILES = {
    "model.int8.onnx": "4cfe030e52d0c7022c9c92856ab34139469adc9ab1349ef496fd3e0f95ed7199",
    "tokens.txt": "89c165b98df7af718ec0e872177279bfad4ade51331f1be92753c9583a1ef30d",
}
DIRECTORY = Path(__file__).resolve().parents[2] / ".voice-model"
_load_lock = Lock()
# One budget across the executor queue, lock and any second merchant pass.
# Leave 100 ms of the 700 ms loan prediction window for inference.
QUEUE_SECONDS = 0.6
_prediction: ContextVar[tuple[Event, float] | None] = ContextVar("prediction", default=None)


async def predict(recognize, pcm: bytes) -> str:
    # Cancelling to_thread cannot stop its worker. Propagate a per-prediction
    # flag through the card wrapper so stale work never starts a queued decode.
    cancelled = Event()
    token = _prediction.set((cancelled, monotonic() + QUEUE_SECONDS))
    try:
        return await asyncio.to_thread(recognize, pcm)
    finally:
        cancelled.set()
        _prediction.reset(token)


def valid(file: Path, expected: str) -> bool:
    if not file.is_file():
        return False
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == expected


def installed() -> bool:
    return all(valid(DIRECTORY / file, digest) for file, digest in FILES.items())


def install(archive: Path | None = None):
    if installed():
        return
    DIRECTORY.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=DIRECTORY) as tmp:
        if archive is None:
            archive = Path(tmp) / "model.tar.bz2"
            with urlopen(URL, timeout=90) as response, archive.open("wb") as output:
                shutil.copyfileobj(response, output)
        if not valid(archive, DIGEST):
            raise ValueError("Recognizer archive checksum mismatch")
        with tarfile.open(archive, "r:bz2") as bundle:
            for entry in bundle:
                name = Path(entry.name).name
                if entry.isfile() and name in FILES:
                    with bundle.extractfile(entry) as src, (Path(tmp) / name).open("xb") as dest:
                        shutil.copyfileobj(src, dest)
        for name, digest in FILES.items():
            if not valid(Path(tmp) / name, digest):
                raise ValueError("Recognizer file checksum mismatch")
        for name in FILES:
            (Path(tmp) / name).replace(DIRECTORY / name)


@lru_cache(maxsize=1)
def _load():
    if not installed():
        return None
    import sherpa_onnx

    model = sherpa_onnx.OfflineRecognizer.from_nemo_ctc(
        model=str(DIRECTORY / "model.int8.onnx"),
        tokens=str(DIRECTORY / "tokens.txt"),
        # The Cloud Run preview has one vCPU, even if host CPUs are visible.
        num_threads=1 if os.getenv("K_SERVICE") else 2,
    )
    busy = Lock()

    def recognize(pcm: bytes) -> str:
        prediction = _prediction.get()
        remaining = prediction[1] - monotonic() if prediction else QUEUE_SECONDS
        if remaining <= 0 or not busy.acquire(timeout=remaining):
            return ""
        try:
            if prediction and (prediction[0].is_set() or monotonic() >= prediction[1]):
                return ""
            stream = model.create_stream()
            samples = [sample / 32768 for sample in memoryview(pcm).cast("h")]
            stream.accept_waveform(16000, samples)
            model.decode_stream(stream)
            return stream.result.text.strip()
        finally:
            busy.release()

    return recognize


def load():
    try:
        with _load_lock:
            return _load()
    except Exception as exc:
        logging.getLogger("meridian.voice").warning("Recognition unavailable: %s", type(exc).__name__)
        return None


def warm_up():
    """Prime one local inference before accepting calls. No microphone or provider traffic."""
    recognize = load()
    if recognize:
        try:
            recognize(bytes(32000))  # One second of mono PCM16 silence at 16 kHz.
        except Exception as exc:
            logging.getLogger("meridian.voice").warning("Recognition warmup failed: %s", type(exc).__name__)


if __name__ == "__main__":
    install()
    print("Verified English recognition model")
