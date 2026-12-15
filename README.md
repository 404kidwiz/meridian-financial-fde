# Meridian Financial

A servicing workspace for synthetic US loans and cards. Ask why a payment changed, compare options and submit a request with explicit approval. All amounts are illustrative. No money moves.

**[Open the live demo](https://meridian-demo-k3trjsynja-uw.a.run.app/)** · [Eight-minute walkthrough](docs/PANEL.md) · [Test results and known limits](docs/FINAL-QA.md)

For a one-minute review on a desktop or laptop, choose **Start guided demo**, then **Compare $2,000**. Look for three months and $404.40 saved. The demo uses synthetic data throughout.

**To try voice**, use **Check audio** to test your speakers and mic locally. The mic check ends after eight seconds and sends no audio. Choose **Start call**. Meridian greets you in English. Wait for **Listening** and say “What if I pay two thousand dollars instead?” By default, the mic pauses during playback. Choose **Stop** to cut a reply short or enable **Interrupt by voice** with headphones. Gemini receives microphone audio during the call. Use synthetic details only. If voice is busy, continue in text in the same session.

The shared preview uses synthetic personas. Other reviewers may see tickets for the same persona. Use the local version for a clean recording, **Reset demo**, **Engineering** and policy changes.

## Try without keys

Run `docker compose up --build` with Docker Compose 2.24 or newer. Open [Meridian on localhost](http://127.0.0.1:8080) once the server starts. No account, microphone or API keys are required.

The source ZIP excludes private keys. If your local checkout already has a configured .env, use a clean extraction for the keyless walkthrough. See [hosted results](docs/LIVE.md) for the live text and synthetic voice checks.

For a walkthrough without installing anything, download and open the [standalone design tour](mockups/Meridian-review.html). Its controls move between examples. The [screenshots](docs/screenshots/) show the working application.

1. Choose **Start guided demo** on Marcus Vance’s Loans screen. The guide opens the same account calculation as **Explain my payment**. Open **Sources** to see why $789.19 became $830.39. The rate reset added $6.20 and a separate ACH return fee added $35.
2. Choose **Compare $2,000** and then **Prepare request**. The $5,000 estimate becomes read-only. The new estimate saves three months and $404.40 of interest.
3. Choose **Review and confirm**. Check the amount and strategy, then confirm. Type the six digits from the **demo inbox** in the verification dialog. Never speak a code.
4. Find the ticket in **Service requests**. The $18,023.23 principal stays unchanged because settlement is a separate event. **Reset demo** lets you repeat the walkthrough.

![Meridian guide with verified payment breakdown and prepayment comparison](docs/screenshots/guide-comparison.png)

### More questions

| Try | What to look for |
| --- | --- |
| “What’s my next EMI?” | A $795.39 scheduled payment and $830.39 total due. The mock account supplies a billing month without a precise day. |
| “My EMI increased this month. Why? What if I prepay ₹50,000?” | The bill breakdown appears on screen. Meridian asks for US dollars before projecting savings. Try “What if I pay $2,000 instead?” No currency conversion occurs. |
| **Check failed payments** | Two ACH failures with different resolutions, one unpaid fee and a waiver review. Ask “What was my last payment?” for the successful November installment. |
| **Check early payoff**, then switch to Elena Rostova | Marcus can request a penalty-free quote. Elena has four credited payments. A 3% fee applies once she reaches six. |
| Marcus → **Dispute a charge** | Review the $489 Apex Cloud Digital charge. Prepare and confirm a dispute, then check the ticket without a code. |

Type “Escalate to an agent” to prepare a callback request in either product. Approval creates a servicing ticket and CRM history entry. Guided text supports the [sample phrases](backend/tests/fixtures/conversations.yaml) and nearby variations. A general conversation needs a hosted provider.

## Developer setup

Use Node 22.12+ with pnpm 10.32.1, uv, Bash, curl and Make. Use `make setup` for dependencies only and `make bench` as a shortcut for `make benchmark`. The locks select Python 3.13 and the SDK versions. From the repository root run `make dev`, then open [the Vite workspace](http://127.0.0.1:5173). The API uses port 8000. Stop both with Ctrl+C. The dev server reads server configuration at startup. Python changes require a restart. Only the policy catalog supports live reload.

| Server configuration | Text | Voice |
| --- | --- | --- |
| Neither key | Guided | Unavailable |
| Only OPENROUTER_API_KEY | Live | Unavailable |
| Only GEMINI_API_KEY | Guided | Gemini Live |
| Both keys | Live | Gemini Live |

Copy `.env.example` to `.env` if missing. Add keys there, never under `frontend/`, and restart. For configured providers, chips show configured capability until a request establishes availability. A failed OpenRouter call falls back to the same guided handlers and shows Degraded. A failed call leaves text available. Use current desktop Chrome on localhost or HTTPS, preferably with headphones. The browser asks for microphone permission when you select **Test mic** or **Start call** for the first time. Try the $5,000 comparison by text and change to $2,000 by voice. See [voice checks](docs/LIVE.md).

On a slow account lookup, a [progress message](docs/screenshots/voice-checking.png) shows what Meridian is checking. Turn on **Push-to-talk** to enable the optional **Wait tone**. The tone plays only while the mic is closed and a lookup is still pending. You can keep reading the verified card while Gemini prepares the spoken reply.

**Use synthetic data only.** OpenRouter receives redacted text with recent context. Gemini receives microphone audio before transcription can redact it. The demo serves allowlisted personas and enables local operator tools by default. A simulated code on the same screen cannot prove possession of another device. Keep new installations private. Set `ALLOW_OPERATOR=false` to hide operator tools and deny those routes. Setting `DEMO_MODE=false` disables persona issuance. The shared preview uses [per-process limits](docs/DEPLOY_GCP.md#shared-review-preview).

## Inspect and change the system

Open **Engineering** for per-turn timings and audit records. In **Failures**, choose **Slow payments** and interrupt a history lookup. Choose **Payments unavailable** to force a 503 followed by a deadline. Ask why the payment changed. The verified rate change remains while the fee cause is unavailable. **Reset faults** restores normal behavior without deleting records. **Reset demo** clears simulated requests across the demo tenant, resets the in-memory policy to the startup version and returns to Marcus. Docker data lives in a named volume. The host uses `backend/meridian.sqlite`.

### Interview exercise · increase the minimum to $500

1. With the original rules, prepare “Request a $499 prepayment to reduce term.” Leave it unconfirmed.
2. In [policies.yaml](backend/app/mock_enterprise/policies.yaml) change only the first rule's `minimum_cents` from `25000` to `50000` and its version from `'2026-12-01'` to `'2026-12-14'`.
3. Choose **Engineering → Policy → Reload policy**. The clause updates automatically. The old approval is invalid. Try $499 and $500, then check the unaffected card dispute.
4. Restore both fields and reload. Run `cd backend && uv run pytest -q tests/test_workflow_extension.py`. The test independently edits a temporary copy and checks stale approval, a preserved receipt, the card and a simulated Gemini tool event.

### Add a read journey in four files

For a read using an existing policy and source, register its handler in [workflow_pack.py](backend/app/platform_core/workflow_pack.py), add the dependency list and presentation to [one pack](workflows/personal_loans.yaml), implement the handler and dispatch in [tool_registry.py](backend/app/platform_core/tool_registry.py) and cover it with a [focused test](backend/tests/test_domain.py). Restart the service. Both providers receive the generated declaration. A generic result can return a title, rows and sources. Extend [guided.py](backend/app/domains/guided.py) for new free-text grammar. A new rule, write or custom presentation needs corresponding validation and UI work.

## Verification

| Command from repository root | Coverage |
| --- | --- |
| `make test` | Isolated Python suite, browser client unit tests and production frontend build |
| `make smoke` | Read-only loan and card questions against a running keyless API on port 8000 |
| `make benchmark` | Isolated external HTTP driver, 1/10/50 sessions, faults and action races. Replaces docs/benchmark.json. |
| `cd frontend && pnpm test:e2e` | Local Chrome against keyless Vite. Resets synthetic accounts. Use `BASE_URL=http://127.0.0.1:8080 pnpm test:e2e` for Docker. |

Use the [eight-minute walkthrough](docs/WALKTHROUGH.md) and [five live interview drills](docs/INTERVIEW.md) for the technical review. The [assignment review](docs/ASSIGNMENT-REVIEW.md) maps the requirements to source files. The [security review](docs/SECURITY-REVIEW.md) explains the controls and remaining gaps.

Review [performance](docs/PERFORMANCE.md), [independent QA](docs/LATENCY-QA.md), [QA history](docs/QA.md), [provider status](docs/LIVE.md), [architecture and scale](docs/ARCHITECTURE.md), [API contracts](docs/CONTRACT.md), [design](DESIGN.md) and [Cloud Run notes](docs/DEPLOY_GCP.md).
