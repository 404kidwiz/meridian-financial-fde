# Preview verification

The reviewer can run the demo without credentials. These checks are for the maintainer who controls the synthetic Cloud Run service.

## Verify one release

1. Wait for Preview QA on the runtime commit. Before rollout, check the zero-traffic revision, including both scoped account snapshots and the operator denial.
2. After rollout, run the [manual live check](LIVE-PREVIEW-CI.md) on that same commit. Keep the preview on this revision for the duration. The workflow consumes provider quota through the public gateway. Do not add provider keys to GitHub.
3. From a checkout containing the runtime commit, with read access through GitHub CLI and Google Cloud CLI, run the following command. Use the application image build ID, not the benchmark build ID. The two run IDs are the numeric GitHub Actions IDs.

```sh
cd backend
uv run --frozen python ../scripts/verify_release.py \
  --commit "$RELEASE_SHA" --project "$GCP_PROJECT" --build "$CLOUD_BUILD_ID" \
  --ci "$PREVIEW_QA_RUN" --live "$LIVE_PROVIDER_RUN"
```

The command reads the pinned Cloud Build source generation, compares every packaged byte against Git, checks the image digest of the revision receiving all traffic, verifies both workflow jobs and the public homepage and health endpoint, then checks the traffic split again. It prints a JSON report only on success. A missing source archive, a skipped job, or a split deployment fails verification. If the build inputs change, review the explicit input list in the verifier.

The check binds workflow runs to the commit and checks the current route. It also checks Cloud Logging for the expected voice upgrade and chat responses during the live run, rejecting any mixed revision. Allow logs to arrive before verifying. This is time correlation, so schedule a quiet window. Concurrent users cannot be distinguished without collecting additional identifiers. Do not share raw service descriptions, logs, credentials or session identifiers.

## Optional failure exercises

From the backend directory with a local Gemini key, the pinned voice model, macOS speech synthesis and ffmpeg, run each program separately. These tests use real billable provider connections through a temporary local gateway. They never inject failures into the public service.

| Command | Expected observation |
| --- | --- |
| `uv run --frozen python ../scripts/voice_capacity_smoke.py --live` | Four persistent calls, four synchronized rounds, a busy fifth caller and a successful retry after a slot opens |
| `uv run --frozen python ../scripts/voice_advisory_smoke.py --live` | A simulated warning arrives during real provider speech. The audio after the warning must reach the browser transport intact and in order. |
| `uv run --frozen python ../scripts/voice_network_smoke.py --live` | A dropped relay connection flushes partial speech. The next turn succeeds without replay. |
| `uv run --frozen python ../scripts/voice_disconnect_smoke.py --live` | A pre-playback disconnect preserves the verified read on a fresh stream. |

Run the [regional benchmark and physical checks](QA.md) separately. Record first audio, reconnection time and answer correctness independently. A successful reconnect does not imply that the next answer started within 1.2 seconds.
