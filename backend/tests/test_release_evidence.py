import io
import json
import runpy
import tarfile
from pathlib import Path

import pytest

verify = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/verify_release.py"))
Mismatch = verify["Mismatch"]


@pytest.mark.parametrize("names", [["a"], ["a", "b"], ["a", "a"], ["../a"], []])
def test_build_archive_requires_exact_set_and_contents(tmp_path, names):
    path = tmp_path / "archive.tgz"
    with tarfile.open(path, mode="w:gz") as out:
        for name in names:
            item = tarfile.TarInfo(name)
            item.size = 1
            out.addfile(item, io.BytesIO(b"x"))
    compare = verify["compare_archive"]
    if names == ["a"]:
        assert compare(path, {"a": b"x"}) == 1
    else:
        with pytest.raises(Mismatch):
            compare(path, {"a": b"x"})
    with pytest.raises(Mismatch):
        compare(path, {"a": b"y"})


def test_live_verification_rejects_skipped_job_and_other_commits(monkeypatch):
    run = verify["workflow"]
    row = dict(
        head_sha="a",
        head_branch="main",
        path=".github/workflows/live-preview.yml",
        event="workflow_dispatch",
        conclusion="success",
        status="completed",
        head_repository={"full_name": verify["REPO"]},
        run_attempt=1,
        run_started_at="now",
    )
    job = {"completed_at": "later", "name": "live", "conclusion": "skipped"}

    def fake(*args):
        return json.dumps({"jobs": [job]} if args[-1].endswith("/jobs") else row)

    monkeypatch.setitem(run.__globals__, "run", fake)
    with pytest.raises(Mismatch):
        run(123, "a", "live-preview", "workflow_dispatch")
    job["conclusion"] = "success"
    with pytest.raises(Mismatch):
        run(123, "other", "live-preview", "workflow_dispatch")
    assert run(123, "a", "live-preview", "workflow_dispatch")["run"] == 123


def test_serving_revision_not_latest_created():
    status = dict(
        url=verify["URL"],
        conditions=[dict(type="Ready", status="True")],
        traffic=[
            dict(revisionName="meridian-demo-live", percent=100),
            dict(revisionName="meridian-demo-candidate"),
        ],
    )
    assert verify["serving"]({"status": status}) == "meridian-demo-live"
    status["traffic"][0]["percent"] = 99
    status["traffic"][1]["percent"] = 1
    with pytest.raises(Mismatch):
        verify["serving"]({"status": status})


def test_live_window_rejects_incomplete_or_mixed_traffic():
    def row(status, revision="current"):
        return {"resource": {"labels": {"revision_name": revision}}, "httpRequest": {"status": status}}

    check = verify["check_window"]
    rows = [row(101)] + [row(200)] * 5
    assert check(rows, "current") == {"voice_upgrades": 1, "chat_responses": 5}
    for bad in (rows[1:], rows[:-1], rows + [row(101, "old")], rows * 17):
        with pytest.raises(Mismatch):
            check(bad, "current")
