# Cloud Run handoff

The root Dockerfile builds the Vite bundle and serves it with FastAPI in one container. The process listens on 0.0.0.0 at the supplied PORT, defaults to 8080, enables `--proxy-headers --forwarded-allow-ips='*'` so Cloud Run's `X-Forwarded-Proto: https` header maps WebSocket upgrades to `wss` behind TLS termination, and uses loopback at that port for internal HTTP. The root `.gcloudignore` excludes `.env`, `.git`, local SQLite files, virtualenvs, `node_modules`, and test outputs from Cloud Build source uploads. Docker Compose binds to localhost. This handoff covers configuration only; verify the deployed revision and retire it after the review.

## Voice dependencies

The build downloads the [English recognizer](../backend/app/voice/NOTICE.txt) from the k2-fsa GitHub release. The installer checks the archive and both files against pinned SHA-256 digests. The image includes about 132 MB of model files. No recognition model download or extra provider credential is needed at runtime.

The first loan call loads the model. Each worker allows one local inference at a time and sends competing or slow inputs to native Gemini. Check setup time, memory and the proportion of `verified_read` and `native` turns on the target CPU. The [voice measurements](FINAL-QA.md) cover sequential calls. Simultaneous voice capacity still needs separate measurement.

## Shared review preview

The existing public preview is a short-lived exception for synthetic data. It uses `ALLOW_OPERATOR=false` and `PREVIEW_LIMITS=true`. The API denies operator scopes even when the browser requests them. Engineering, policy reload, reset and fault injection are available locally. The server assigns a private review scope on each fresh visit. Authenticated switches retain that scope. Ticket history and verification failures are separated by review and customer. Public reloads start a fresh synthetic visit. This separation is for demonstrations only.

One process admits four simultaneous calls for up to 12 minutes each. Each process allows 240 new visits, 2,400 authenticated chat turns, 20 Gemini connection attempts including reconnects and 120 OpenRouter planning attempts per rolling hour. A visit shares an eight-attempt voice allowance across reconnects and account switches. A one-hour [cookie](CONTRACT.md) preserves that allowance across a reload while the server retains the visit. A separate browser or cleared cookie can get a new allowance. The process-wide limit still applies. Switching customers within a signed-in visit keeps its scope. A new login clears expired visit data. Guided questions can skip the planner. Voice reports capacity and leaves text available. Text falls back to guided rules and reports Degraded. These bounds reset on instance replacement. They cannot guarantee a billing ceiling or fairness between reviewers. Use project quotas, cost alerts and a controlled demo window. Retire the preview after review.

## Checking the public release

Verify the revision and traffic split before and after the sample. Check the serving image digest, health endpoint, asset hashes, a loan and a card snapshot, and denial of operator access. Leave public operator controls and fault injection disabled. Use synthetic read-only prompts and keep routine smoke checks read-only. Reserve synthetic submissions for an isolated acceptance walkthrough.

The opt-in `--hosted` driver uses the fixed HTTPS preview origin and a servicing-only session. It sends real-time synthetic PCM over the public WebSocket. It needs macOS `say` and ffmpeg. It never needs a provider key on the client. **The hosted run incurs Gemini charges.** The report command grades the saved file offline.

```bash
cd backend
records=$(mktemp -t meridian-voice)
uv run --frozen python ../scripts/voice_trials.py --hosted --count 10 --runs 5 > "$records"
uv run --frozen python ../scripts/voice_trials.py --report "$records"
```

During the sixth trial of each call, the hosted driver starts the replacement utterance at the first `audio_start` of the payment-history answer. It requires a real interruption flush and a new generation for the replacement answer. The local driver uses a deliberately slow lookup and interrupts at `pending`. Both measure first non-silent PCM from the end of the replacement question. Compare the two runs with that difference in mind. An incomplete sequence or failed threshold produces a nonzero report exit code.

## Private demo configuration

1. Build the Dockerfile for linux/amd64 in Cloud Build or a compatible builder. Store the image in a private Artifact Registry repository. Pin the resulting digest.
2. Use a dedicated service account. Reference Secret Manager versions for OPENROUTER_API_KEY, GEMINI_API_KEY, INTERNAL_SECRET and JWT_SECRET. Generate independent high-entropy secrets of at least 32 characters for the last two. Grant read access only to those versions. Keep the service private behind authenticated ingress that supports WebSocket upgrades. Use an authenticated same-origin proxy for browsers.
3. Set ORIGINS to a JSON array containing the exact HTTPS browser origin. Set DB_PATH to /tmp/meridian.sqlite and keep one Uvicorn worker. Cap the demo at one instance. Enable affinity as a best effort. Configure a 3,600-second request timeout, allow streaming without buffering and size concurrency from measurements. Set ALLOW_OPERATOR=false for a customer-only demonstration.
4. Verify the health endpoint, first useful SSE event, WebSocket origin and first-frame authentication. Exclude path IDs and request bodies from proxy logs and Cloud Logging exports. Keep a keyless local session ready. End and restart the call before the platform timeout. Retire the revision after the review.

The gateway can recover a short upstream disconnect. Instance replacement loses session and voice handles and can erase local SQLite. Affinity provides no durability. A Cloud Run rollout also replaces the packaged policy file. Keep policy editing local. Move session ownership and operations to durable shared services before adding replicas or using real customer data.

## Illustrative service template

This example is unvalidated. Replace the image digest, private HTTPS origin, identity and secret versions for the chosen project. Manage invoker permissions separately. Keep new installations private.

```yaml
apiVersion: serving.knative.dev/v1
kind: Service
metadata:
  name: meridian-demo
  annotations:
    run.googleapis.com/ingress: internal-and-cloud-load-balancing
spec:
  template:
    metadata:
      annotations:
        autoscaling.knative.dev/maxScale: '1'
        run.googleapis.com/sessionAffinity: 'true'
    spec:
      serviceAccountName: meridian@PROJECT_ID.iam.gserviceaccount.com
      timeoutSeconds: 3600
      containerConcurrency: 50
      containers:
        - image: REGION-docker.pkg.dev/PROJECT_ID/REPOSITORY/meridian@sha256:DIGEST
          ports:
            - containerPort: 8080
          env:
            - name: DB_PATH
              value: /tmp/meridian.sqlite
            - name: ORIGINS
              value: '["https://demo.example.invalid"]'
            - name: ALLOW_OPERATOR
              value: 'false'
            - name: PREVIEW_LIMITS
              value: 'true'
            - name: GEMINI_THINKING_LEVEL
              value: MINIMAL
            - name: JWT_SECRET
              valueFrom:
                secretKeyRef: {name: meridian-jwt, key: '1'}
            - name: INTERNAL_SECRET
              valueFrom:
                secretKeyRef: {name: meridian-internal, key: '1'}
            - name: OPENROUTER_API_KEY
              valueFrom:
                secretKeyRef: {name: meridian-text, key: '1'}
            - name: GEMINI_API_KEY
              valueFrom:
                secretKeyRef: {name: meridian-voice, key: '1'}
```

## Teardown after review

Delete the Cloud Run service (and optional demo secrets) once the interview walkthrough is complete so no public endpoint or live-key quota remains exposed:

```bash
gcloud run services delete meridian-demo --project=PROJECT_ID --region=REGION --quiet
```

## Roll back the December 16 preview

Stop the walkthrough if the wrong account or charge appears, approvals duplicate, or operator controls become available. Pause access for any isolation or authorization failure. Only switch to a revision known to be unaffected.

The [public rehearsal](FINAL-QA.md) switched all traffic from `meridian-demo-voice-6275884a725e` to the known earlier build `meridian-demo-voice-b40803671805` and back. We verified traffic, digests, health, assets, both products and operator denial at each step. The current release `meridian-demo-voice-9be721b237ad` was promoted later and has not been rolled back. The commands below use the earlier rehearsed target. Recheck its readiness and image digest `sha256:e6fc8fe0e846c844a6e119136af7516adf0ee3535bfac20633bd1d72424df4b8` before a switch. It predates the latest accessibility, recovery and card lookup changes. Always verify that a regression is absent there before routing visitors.

```bash
gcloud run services describe meridian-demo --project=creditai-465215 --region=us-west1 --format='yaml(status.traffic)'
gcloud run revisions describe meridian-demo-voice-b40803671805 --project=creditai-465215 --region=us-west1 --format='yaml(status.conditions,status.imageDigest)'
# Only during an approved rollback to this known revision
gcloud run services update-traffic meridian-demo --project=creditai-465215 --region=us-west1 --to-revisions=meridian-demo-voice-b40803671805=100
```

Repeat the traffic check. Start a fresh synthetic visit and check health, assets, both account snapshots, operator denial, microphone denial and text fallback. Expect open sessions to need a restart. Record the incident and keep the offline tour available until a corrected candidate passes the zero-traffic checks and the public walkthrough.
