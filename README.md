# Meridian Financial

**Synthetic preview only.** [Regional QA](docs/FINAL-QA.md) verified 50/50 loan voice turns, 10/10 card lookups and 5/5 text requests. One browser lookup took 18 seconds and needed clarification. See the [reliability limits](docs/FINAL-QA.md#connection-history) before a walkthrough. Submission remains on hold. [Independent review, 74/100](docs/ANTIGRAVITY-AUDIT.md)

A servicing workspace for synthetic US loans and cards. Ask why a payment changed, compare options and submit a request with explicit approval. All amounts are illustrative. No money moves.

**[Open the customer preview](https://meridian-demo-k3trjsynja-uw.a.run.app/)** · [Production readiness](docs/PRODUCTION-READINESS.md) · [Eight-minute presenter walkthrough (local only)](docs/PANEL.md) · [Test results and known limits](docs/FINAL-QA.md)

For a one-minute review in Chrome, choose **Compare loan options**, then **Compare $2,000**. Look for three months and $404.40 saved. All financial data is synthetic.

**To try voice**, use **Check audio** to test your speakers and mic locally. The mic check ends after eight seconds and sends no audio. Choose **Start call**. Meridian greets you in English. If the welcome loads late, the call skips it. Wait for **Listening** and say “What if I pay two thousand dollars instead?” By default, the mic pauses during playback. Choose **Stop** to cut a reply short or enable **Interrupt by voice** with headphones. Gemini can receive microphone audio during the call. Use synthetic details only. If voice is busy, continue in text in the same session.

Each new visit to the public preview starts a separate workspace. Switching products or customers within a visit keeps your synthetic tickets. Reloading opens a fresh workspace. A one-hour cookie keeps the same voice connection allowance across reloads. It cannot restore account access. Three incorrect verification codes pause verification for that customer within your visit. The countdown shows when **Start again** becomes available. Use the local build for **Reset demo**, **Engineering** and policy changes.

## Try without keys

Run `docker compose up --build` with Docker Compose 2.24 or newer. Open [Meridian on localhost](http://127.0.0.1:8080) once the server starts. No account, microphone or API keys are required.

The source ZIP excludes private keys. If your local checkout already has a configured .env, use a clean extraction for the keyless walkthrough. See [hosted results](docs/LIVE.md) for the live text and synthetic voice checks.

For a walkthrough without installing anything, download and open the [standalone design tour](mockups/Meridian-review.html). Its controls move between examples. The [screenshots](docs/screenshots/) show the working application.

1. Choose **Compare loan options** on Marcus Vance’s Loans screen. The guide opens the same account calculation as **Explain my payment**. Open **Sources** to see why $789.19 became $830.39. The rate reset added $6.20 and a separate ACH return fee added $35.
2. Choose **Compare $2,000** and then **Prepare request**. The $5,000 estimate becomes read-only. The new estimate saves three months and $404.40 of interest.
3. Choose **Review and confirm**. Check the amount and strategy, then confirm. Type the six digits from the **demo inbox** in the verification dialog. Never speak a code.
4. Reopen the receipt in **Activity & requests**. The $18,023.23 principal stays unchanged because settlement is a separate event. **Reset demo** lets you repeat the walkthrough.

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

## Try the boundary cases

Use the customer selector at the top. Only Marcus has a card. Loan-only profiles provide shortcuts to the next bill, the last settled installment, failed payments and early payoff. No profile can access a different customer’s requests.

| Customer | What to check |
| --- | --- |
| Priya Shah | Her first bill is $401.93. The payment ledger is empty and the last-payment lookup explains why. |
| Jonah Reed | Five payments count toward payoff. The December ACH attempt timed out, remains unresolved and has no fee. |
| Nadia Ortiz | At exactly six payments she meets the fixed-rate payoff rule with a 3% fee. An October return recovered. The $542.73 installment plus a $35 return fee makes $577.73 due. Her one-time waiver was used. |
| Theo Park | A 0% loan has one $200 installment left. Try a $250 partial prepayment. Meridian points to payoff because the remaining principal is below the minimum. |
| Marcus Vance · Cards | Choose **Activity & requests**. Review a pending $72.50 authorization or an $84 reversal. A $129 purchase is on day 60 of the dispute window. A $164 purchase is on day 61. Only the former qualifies. |

Type “Dispute the $27.50 charge” in Cards. Two transactions match. Choose Juniper Books or Northline Cafe from **Activity & requests**, then check that the merchant and amount match before confirming. No dispute should be prepared from the amount alone.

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

**Use synthetic data only.** Guided questions can bypass planning. When external planning is needed, OpenRouter receives redacted text with recent context. A successful guided smoke check alone does not establish live planner availability. Native Gemini input sends microphone audio before transcription can redact it. The demo serves allowlisted personas and enables local operator tools by default. A simulated code on the same screen cannot prove possession of another device. Keep new installations private. Set `ALLOW_OPERATOR=false` to hide operator tools and deny those routes. Setting `DEMO_MODE=false` disables persona issuance. The shared preview uses [per-process limits](docs/DEPLOY_GCP.md#shared-review-preview).

### Voice routing and model setup

For short hands-free loan questions and explicit card lookups by merchant or USD amount, the server can recognize English locally, run a read-only tool and send the verified answer to Gemini Live for speech. Push-to-talk, dispute requests, unclear speech and unsupported requests use Gemini's microphone input. Only the screen can approve an action. Review the amount on the card before continuing.

`make dev` and the Docker build install a checksum-verified English model (about 104 MB to download). After `make setup`, use `make voice-model` to install it separately. For a local run without downloading the model, use `make setup` and `bash scripts/dev.sh`. An absent or unavailable model leaves native Gemini voice available when configured. No downloads take place during a call.

The server uses NVIDIA FastConformer CTC Large English under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), converted and quantized by k2-fsa. See the [model attribution and source](backend/app/voice/NOTICE.txt).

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
| `cd backend && uv run --frozen python ../scripts/voice_trials.py --report ../docs/voice-gemini-latency.jsonl` | Recheck the 50 local gateway trials offline. Both first-audio targets passed. |
| `cd backend && uv run --frozen python ../scripts/voice_trials.py --report ../docs/voice-cloud-run-validation-2026-12-16.jsonl` | Recheck the [latest 50 public voice trials](docs/FINAL-QA.md) offline. Both loan latency targets passed. |
| `cd backend && uv run --frozen python ../scripts/preview_trials.py cards --report ../docs/cards-cloud-run-validation-2026-12-16.jsonl` | Grade the ten synthetic card lookups offline. |
| `cd backend && uv run --frozen python ../scripts/preview_trials.py planner --report ../docs/planner-cloud-run-validation-2026-12-16.jsonl` | Grade the five free-form text checks offline. |
| `cd backend && uv run --frozen python ../scripts/replay_card_reads.py` | Local Mac replay of ten synthetic card reads using say, ffmpeg and the English model. No provider credentials needed. |
| `make benchmark` | Isolated external HTTP driver, 1/10/50 sessions, faults and action races. Replaces docs/benchmark.json. |
| `cd frontend && pnpm test:e2e` | Local Chrome against keyless Vite. Resets synthetic accounts. Use `BASE_URL=http://127.0.0.1:8080 pnpm test:e2e` for Docker. |

Use the [eight-minute walkthrough](docs/WALKTHROUGH.md) and [five live interview drills](docs/INTERVIEW.md) for the technical review. The [assignment review](docs/ASSIGNMENT-REVIEW.md) maps the requirements to source files. The [security review](docs/SECURITY-REVIEW.md) explains the controls and remaining gaps.

Review [performance](docs/PERFORMANCE.md), [independent QA](docs/LATENCY-QA.md), [QA history](docs/QA.md), [provider status](docs/LIVE.md), [architecture and scale](docs/ARCHITECTURE.md), [API contracts](docs/CONTRACT.md), [design](DESIGN.md) and [Cloud Run notes](docs/DEPLOY_GCP.md).
