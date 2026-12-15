# Cloud Run handoff

The root Dockerfile builds the Vite bundle and serves it with FastAPI in one container. The process listens on 0.0.0.0 at the supplied PORT, defaults to 8080, enables `--proxy-headers --forwarded-allow-ips='*'` so Cloud Run's `X-Forwarded-Proto: https` header maps WebSocket upgrades to `wss` behind TLS termination, and uses loopback at that port for internal HTTP. The root `.gcloudignore` excludes `.env`, `.git`, local SQLite files, virtualenvs, `node_modules`, and test outputs from Cloud Build source uploads. Docker Compose binds to localhost. This handoff covers configuration only; verify the deployed revision and retire it after the review.

## Shared review preview

The existing public preview is a short-lived exception for synthetic data. It uses `ALLOW_OPERATOR=false` and `PREVIEW_LIMITS=true`. The API denies operator scopes even when the browser requests them. Engineering, policy reload, reset and fault injection are available locally. Ticket history is shared by synthetic customer and account.

One process admits four simultaneous calls for up to 12 minutes each. Each rolling hour allows 20 Gemini connection attempts, including reconnects, and 120 OpenRouter planning requests. Voice reports capacity and leaves text available. Text falls back to guided rules and reports Degraded. These bounds reset on instance replacement. They cannot guarantee a billing ceiling or fairness between reviewers. Use project quotas, cost alerts and a controlled demo window. Retire the preview after review.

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
