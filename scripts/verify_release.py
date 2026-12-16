"""Read-only verification of the deployed synthetic preview. See docs/RELEASE.md."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import httpx

REPO = "404kidwiz/meridian-financial-fde"
URL = "https://meridian-demo-k3trjsynja-uw.a.run.app"
ROOT = Path(__file__).resolve().parents[1]
INPUTS = """
.dockerignore .gcloudignore Dockerfile Makefile backend/.python-version backend/app
backend/pyproject.toml backend/uv.lock workflows frontend/index.html frontend/package.json
frontend/pnpm-lock.yaml frontend/src frontend/public frontend/playwright.config.ts
frontend/tsconfig.json frontend/vite.config.ts
""".split()


class Mismatch(Exception):
    pass


def require(condition, message):
    if not condition:
        raise Mismatch(message)


def run(*args):
    # Never pass command output or upstream errors straight through to the report.
    return subprocess.run(
        args, cwd=ROOT, capture_output=True, check=True, timeout=120
    ).stdout


def workflow(run_id, commit, filename, event):
    row = json.loads(run("gh", "api", f"repos/{REPO}/actions/runs/{run_id}"))
    require(
        row["head_sha"] == commit
        and row["head_branch"] == "main"
        and row["path"] == f".github/workflows/{filename}.yml"
        and row["event"] == event
        and row["conclusion"] == "success"
        and row["status"] == "completed"
        and row["head_repository"]["full_name"] == REPO,
        f"{filename} is not a successful main run on the selected commit",
    )
    jobs = json.loads(run("gh", "api", f"repos/{REPO}/actions/runs/{run_id}/jobs"))[
        "jobs"
    ]
    name = "live" if filename == "live-preview" else "synthetic"
    require(
        any(job["name"] == name and job["conclusion"] == "success" for job in jobs),
        f"{filename} job was skipped or unsuccessful",
    )
    return {
        "run": run_id,
        "attempt": row["run_attempt"],
        "started": row["run_started_at"],
        "ended": next(job["completed_at"] for job in jobs if job["name"] == name),
    }


def compare_archive(archive, expected):
    seen = set()
    with tarfile.open(archive, "r:gz") as bundle:
        for member in bundle:
            if member.isdir():
                continue
            path = member.name.removeprefix("./")
            require(
                member.isfile() and path in expected and path not in seen,
                "Unexpected archive entry",
            )
            require(member.size == len(expected[path]), "Source file length mismatch")
            with bundle.extractfile(member) as stream:
                require(
                    stream.read() == expected[path], "Source file bytes differ from Git"
                )
            seen.add(path)
    require(seen and seen == expected.keys(), "Missing build inputs")
    return len(seen)


def verify_build(build_id, commit, project, flags):
    build = json.loads(
        run("gcloud", "builds", "describe", build_id, *flags, "--format=json")
    )
    require(build["status"] == "SUCCESS", "Build did not succeed")
    [image] = build["results"]["images"]
    digest = image["digest"]
    require(re.fullmatch(r"sha256:[0-9a-f]{64}", digest), "Invalid image digest")
    source = build["sourceProvenance"]["resolvedStorageSource"]
    require(
        source["bucket"] == project + "_cloudbuild"
        and re.fullmatch(r"source/[\w.-]+", source["object"])
        and str(source["generation"]).isdigit(),
        "Unexpected build source",
    )
    uri = f"gs://{source['bucket']}/{source['object']}#{source['generation']}"
    names = (
        run("git", "ls-tree", "-rz", "--name-only", commit, "--", *INPUTS)
        .decode()
        .split("\0")
    )
    expected = {p: run("git", "show", f"{commit}:{p}") for p in names if p}
    with tempfile.TemporaryDirectory() as tmp:
        archive = str(Path(tmp) / "source.tar.gz")
        run("gcloud", "storage", "cp", uri, archive, f"--project={project}", "--quiet")
        count = compare_archive(archive, expected)
    return digest, count


def serving(service):
    status = service["status"]
    require(status["url"] == URL, "Unexpected public origin")
    require(
        any(
            r["type"] == "Ready" and r["status"] == "True" for r in status["conditions"]
        ),
        "Service is not ready",
    )
    routes = [t for t in status["traffic"] if t.get("percent", 0)]
    require(
        len(routes) == 1 and routes[0]["percent"] == 100,
        "Traffic is split or incomplete",
    )
    revision = routes[0]["revisionName"]
    require(
        re.fullmatch(r"meridian-demo-[a-z0-9-]+", revision), "Invalid serving revision"
    )
    return revision


def check_window(rows, revision):
    # Exclude all URLs from the result because voice paths contain session IDs.
    require(len(rows) < 100, "Window too busy for bounded verification")
    require(
        all(r["resource"]["labels"]["revision_name"] == revision for r in rows),
        "Other revisions served requests during the live check",
    )
    statuses = [r["httpRequest"]["status"] for r in rows]
    require(
        statuses.count(101) >= 1 and statuses.count(200) >= 5,
        "Missing live request evidence. Allow for Cloud Logging ingestion delay.",
    )
    return {
        "voice_upgrades": statuses.count(101),
        "chat_responses": statuses.count(200),
    }


def live_window(project, live, revision):
    start = datetime.fromisoformat(live["started"]).isoformat()
    stop = datetime.fromisoformat(live["ended"]).isoformat()
    query = (
        'resource.type="cloud_run_revision" AND resource.labels.service_name="meridian-demo" '
        'AND resource.labels.location="us-west1" '
        f'AND timestamp>="{start}" AND timestamp<="{stop}" '
        'AND ((httpRequest.status=101 AND httpRequest.requestUrl:"/ws/voice/") '
        'OR (httpRequest.status=200 AND httpRequest.requestUrl:"/api/chat/turn"))'
    )
    rows = json.loads(
        run(
            "gcloud",
            "logging",
            "read",
            query,
            f"--project={project}",
            "--limit=100",
            "--format=json(resource.labels.revision_name,httpRequest.status)",
        )
    )
    return check_window(rows, revision)


def verify(args):
    require(re.fullmatch(r"[a-f0-9]{40}", args.commit), "Expected full Git commit")
    require(re.fullmatch(r"[a-f0-9-]{36}", args.build), "Expected Cloud Build ID")
    require(re.fullmatch(r"[a-z][a-z0-9-]+", args.project), "Expected GCP project ID")
    flags = [f"--project={args.project}", "--region=us-west1", "--quiet"]
    ci = workflow(args.ci, args.commit, "preview", "push")
    live = workflow(args.live, args.commit, "live-preview", "workflow_dispatch")
    digest, count = verify_build(args.build, args.commit, args.project, flags)

    def active():
        return serving(
            json.loads(
                run(
                    "gcloud",
                    "run",
                    "services",
                    "describe",
                    "meridian-demo",
                    *flags,
                    "--format=json(status.url,status.conditions,status.traffic)",
                )
            )
        )

    revision = active()
    deployed = json.loads(
        run(
            "gcloud",
            "run",
            "revisions",
            "describe",
            revision,
            *flags,
            "--format=json(status.imageDigest,metadata.creationTimestamp)",
        )
    )
    require(
        deployed["status"]["imageDigest"].endswith("@" + digest),
        "Serving image differs from build",
    )
    created = datetime.fromisoformat(deployed["metadata"]["creationTimestamp"])
    require(
        datetime.fromisoformat(live["started"]) >= created,
        "Live workflow predates revision",
    )
    window = live_window(args.project, live, revision)
    with httpx.Client(timeout=15, trust_env=False) as client:
        page = client.get(URL).raise_for_status()
        require(
            "Meridian Financial" in page.text
            and page.headers.get("x-frame-options") == "DENY",
            "Unexpected homepage or missing frame protection",
        )
        require(
            client.get(URL + "/api/health").raise_for_status().json()
            == {"status": "ok"},
            "Health check failed",
        )
    require(active() == revision, "Serving revision changed during verification")
    return dict(
        workflow_window=window,
        verified_at=datetime.now(timezone.utc).isoformat(),
        commit=args.commit,
        ci=ci,
        live=live,
        build=args.build,
        files=count,
        revision=revision,
        image_digest=digest,
        homepage_sha256=hashlib.sha256(page.content).hexdigest(),
        traffic=100,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("commit", "project", "build", "ci", "live"):
        parser.add_argument(
            "--" + name, required=True, type=int if name in {"ci", "live"} else str
        )
    try:
        print(json.dumps(verify(parser.parse_args()), indent=2))
    except Mismatch as exc:
        sys.exit(str(exc))
    except Exception as exc:
        sys.exit(f"Release verification incomplete ({type(exc).__name__})")
