"""Exercise model integrity with a tiny local archive and no network access."""

import hashlib
import io
import tarfile

import pytest

from app.voice import read_model


def digest(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def archive(tmp_path, monkeypatch):
    model = {name: name.encode() for name in read_model.FILES}
    path = tmp_path / "fixture.tar.bz2"
    with tarfile.open(path, "w:bz2") as bundle:
        for name, data in (model | {"extra.wav": b"skip"}).items():
            entry = tarfile.TarInfo("release/" + name)
            entry.size = len(data)
            bundle.addfile(entry, io.BytesIO(data))
    monkeypatch.setattr(read_model, "DIRECTORY", tmp_path / "model")
    monkeypatch.setattr(read_model, "DIGEST", digest(path.read_bytes()))
    monkeypatch.setattr(read_model, "FILES", {k: digest(v) for k, v in model.items()})
    monkeypatch.setattr(read_model, "urlopen", lambda *a, **kw: pytest.fail("Unexpected download"))
    return path


def test_install_checks_contents_and_reuses_only_the_pinned_files(archive):
    read_model.install(archive)
    assert read_model.installed()
    assert {f.name for f in read_model.DIRECTORY.iterdir()} == set(read_model.FILES)
    read_model.install()  # Already installed. No network on a repeated setup.
    (read_model.DIRECTORY / "tokens.txt").write_bytes(b"truncated")
    assert not read_model.installed()
    read_model.install(archive)
    assert read_model.installed()


def test_corrupt_archive_cannot_install(archive):
    archive.write_bytes(b"bad archive")
    with pytest.raises(ValueError, match="archive checksum"):
        read_model.install(archive)
    assert not list(read_model.DIRECTORY.iterdir())


def test_corrupt_member_leaves_no_partial_install(archive, monkeypatch):
    monkeypatch.setitem(read_model.FILES, "tokens.txt", digest(b"wrong tokens"))
    with pytest.raises(ValueError, match="file checksum"):
        read_model.install(archive)
    assert not list(read_model.DIRECTORY.iterdir())


def test_runtime_never_fetches_missing_or_corrupt_weights(archive):
    read_model._load.cache_clear()
    try:
        assert read_model.load() is None
        read_model.install(archive)
        (read_model.DIRECTORY / "model.int8.onnx").write_bytes(b"corrupt")
        read_model._load.cache_clear()
        assert read_model.load() is None
    finally:
        read_model._load.cache_clear()


def test_warmup_is_local_and_uses_only_silence(monkeypatch):
    samples = []
    monkeypatch.setattr(read_model, "load", lambda: samples.append)
    read_model.warm_up()
    assert samples == [bytes(32000)]


def test_warmup_failure_leaves_native_fallback_available(monkeypatch, caplog):
    def fail(_):
        raise RuntimeError("private decoder details")

    monkeypatch.setattr(read_model, "load", lambda: fail)
    read_model.warm_up()
    assert "private decoder details" not in caplog.text
    monkeypatch.setattr(read_model, "load", lambda: None)
    read_model.warm_up()
