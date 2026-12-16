# Optional live provider smoke check

[Live provider smoke](../.github/workflows/live-preview.yml) runs separately from keyless Preview QA. Dispatch it after deployment, outside other voice benchmarks. Each run consumes GitHub macOS minutes, preview quota and potentially billable Gemini and OpenRouter requests. No provider key goes to GitHub. The synthetic Cloud Run preview holds those credentials.

From the original repository with GitHub Actions write access, run

```sh
gh workflow run live-preview.yml --ref main -f confirm=RUN_LIVE_SYNTHETIC
gh run list --workflow live-preview.yml --limit 3
```

Open the corresponding **Live provider smoke** run and inspect its **live** job summary. In the Actions web UI select **Run workflow**, select **main** and enter `RUN_LIVE_SYNTHETIC`. A skipped job is no evidence of acceptance. The workflow has no push or pull-request triggers. The job requires the original repository and main as default branch. Runs are serialized, checkout is pinned and the read-only repository token is not persisted.

The client uses the existing macOS speech synthesizer and ffmpeg on ten fixed transaction questions in one call. This includes the $129 cutoff case and ambiguous same-price merchants identified by name. Five free-form text prompts exercise the planner. The [existing trial grader](../scripts/preview_trials.py) requires live capability, scoped accounts, matching evidence, audio signal and complete safe text responses. No approval routes are exercised. No retry is scheduled by the client. The probe has a five-minute deadline inside a twelve-minute job.

The summary and log include UTC times, target, verified counts and numeric timings in prompt order. Failure messages omit raw responses, identifiers and credentials. A successful run checks functional behavior. Absolute latency depends on runner geography. Use the regional benchmark for performance claims. The workflow commit identifies the client. Pair the run time with Cloud Run traffic records to identify the deployed revision.

To check the driver offline, run `cd backend && uv run --frozen pytest -q tests/test_live_preview.py tests/test_preview_trials.py`. To run the same billable check locally with macOS speech and ffmpeg, run `cd backend && uv run --frozen python ../scripts/live_preview.py --hosted`.
