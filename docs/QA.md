# Independent QA Report

See the [December 16 release checks](FINAL-QA.md) for current test counts and limits. The rest of this document records the December 14 checkpoint, including the earlier submission retest on `0c5be70`.

### Isolated Gemini disconnect check

On macOS with the local voice model installed and a server key in the project environment, run `cd backend && uv run --frozen python ../scripts/voice_disconnect_smoke.py --live`. This opt-in smoke test uses two billable Gemini Live connections, an ephemeral loopback server, temporary synthetic data and a synthesized question. It closes the actual provider stream after sending the verified result. It requires a fresh stream, a matching generation, disconnect telemetry and a completed answer. It leaves the shared preview alone.

For an interruption after playback starts, run `cd backend && uv run --frozen python ../scripts/voice_network_smoke.py --live` under the same conditions. This billable test relays encrypted Gemini traffic through a disposable local socket. It drops the connection after the first non-silent packet, checks the flush and reconnect, watches for replay for one second and verifies a new comparison. A provider shutdown advisory is a separate event.

The Playwright speaker loopback test feeds a delayed copy of the welcome clip and a test reply back to a synthetic microphone. It requires silent outgoing packets during playback and a positive caller signal afterward. Check actual room echo separately with speakers and headphones.

**Historical checkpoint date** · December 14, 2026

**Scope:** Keyless local and Docker demo, including browser usability, action safety, failure recovery, authentication, and PII handling.

## Voice latency release

The [independent QA run](LATENCY-QA.md) passed 201 backend tests including Chrome with simulated audio, 13 frontend tests, 11 browser journeys and 11 detector fixtures. The release lead repeated the checks in a separate clean extraction and passed 4/4 API smoke checks and 11/11 Chrome journeys against the local Docker build. The [load test](PERFORMANCE.md) and [hosted acceptance results](LIVE.md) use separate clocks. Passing the browser suite does not establish speech latency.

## Earlier hardened release

The [earlier independent review](RELEASE-QA.md), [security review](SECURITY-REVIEW.md) and [assignment audit](ASSIGNMENT-REVIEW.md) cover the hardened build. In a clean credential-free export the implementation lead passed 159 Python tests, including the optional headless voice integration, plus Ruff, 10 frontend unit tests and a production build. Docker passed 4/4 smoke checks and 10/10 Chrome scenarios in 53.2 seconds. [The release benchmark](benchmark-hardened.json) matches this application digest. See [live provider evidence](LIVE.md) for separate hosted checks. Earlier counts below reflect earlier checkpoints.

## Original independent verdict

**PASS for the keyless release artifact. PARTIAL for hosted voice-provider acceptance.**

The rebuilt Docker artifact passed the complete seven-test Playwright suite, and the current backend and frontend passed their unit, lint, and build gates. The guided demo supports the intended first-two-minute reviewer path, action confirmation with OTP, customer switching, chaos presets, recovery, and reviewer-facing engineering evidence.

The independent run used Guided mode. The local provider keys were blank at the independent checkpoint. The subsequent [hosted tests](LIVE.md) were run separately by the implementation lead.

## Acceptance Evidence

| Area | Independent evidence | Result |
| --- | --- | --- |
| Release browser suite | `BASE_URL=http://127.0.0.1:8080 pnpm exec playwright test --output=/tmp/meridian-qa-final` in `frontend/` | **7 passed (40.5s)** |
| Backend tests | `uv run pytest -q` in `backend/` | **131 passed (7.12s)** at the QA checkpoint |
| Backend lint | `uv run ruff check app tests` in `backend/` | **All checks passed** |
| Frontend tests | `pnpm test` in `frontend/` | **10 passed across 3 files** |
| Frontend build | `pnpm build` in `frontend/` | **Succeeded; 1,761 modules transformed** |
| Compose validity | `docker compose config -q` | **Passed** |
| Setup/benchmark aliases | `make -n setup bench` | **Passed** |
| Load benchmark | First passing project benchmark | **260/260 requests; 50 concurrent, p95 987.32 ms** |

## Browser Walkthrough

The reviewer walkthrough covered these steps.

1. Marcus Loans opened in Guided mode with voice explicitly unavailable, masked account information, and the synthetic-data banner.
2. “Explain my payment” showed how the prior payment changed. The `$789.19` payment plus a `$6.20` rate adjustment and a separate `$35.00` fee brought the total to `$830.39`. The comparison used a `$5,000` prepayment.
3. Changing to `$2,000` superseded the previous calculation. “Reduce term” produced a `$2,000` proposal with a masked account and explicit “nothing submitted” language.
4. “Review and confirm” opened a separate confirmation dialog. Confirming advanced to the six-digit OTP step; successful verification produced one receipt and service request. Receipt and ticket identifiers survived account reload, and principal remained `$18,023.23`.
5. Reset returned the demo to its initial “Choose a question” state with no open requests.
6. The Engineering drawer exposed Trace, Failures, Policy, and Audit views. “Payments unavailable” produced a verified partial answer with missing-field disclosure; resetting faults and retrying restored the complete answer.
7. Switching to Elena Rostova showed the restricted workflow, masked account ending `1094`, and the early-payoff guidance with “Today,” “After 6 payments,” and the `3%` fee. The disallowed card action remained disabled.

No browser console errors or warnings were observed during the initial reviewer path.

## Security and Adversarial Checks

An isolated forced-keyless backend was run on port `8027` with a separate SQLite database.

- Unauthenticated snapshots returned `401`; non-operator telemetry returned `403`; modified session claims returned `403`.
- Direct mock-service access without the internal secret returned `403`.
- Cross-customer prompts were denied without leaking the other customer or account data.
- Cross-customer action status and confirmation requests returned `404`.
- The `$2,000` reduce-term action required OTP. The code was not present in traces, and confirmation replay returned the original receipt rather than creating a duplicate.
- Traces did not contain raw customer, session, or account identifiers. An arbitrary email canary was absent from trace and session responses.
- A fresh direct Uvicorn run did not emit full session/action URLs after the access-log filtering fix.
- The slow-payments preset delayed the dependency by approximately `1.67s`. The unavailable-payments preset returned a guided partial response with explicit missing fields; normal recovery restored total due to `83039` cents. Invalid presets returned `422`.

Static inspection also confirmed that action execution is bound to a signed immutable proposal and the authenticated tenant/customer/workflow/account scope, revalidates policy and account state, limits OTP attempts, and persists idempotency. WebSocket authentication occurs in the first frame, tokens are not placed in URLs, and origin checks are present.

## Resolved During QA

- Two scenarios timed out during earlier Docker checks. The suite passed **7/7** on the stable rebuilt image. The cause of the earlier timeouts was not isolated.
- Direct Uvicorn access logging initially exposed full identifier-bearing paths. The application now filters or disables those access logs. A fresh isolated run confirmed the paths were no longer emitted.

## Gaps

- Hosted OpenRouter and Gemini Live provider connections, microphone capture, audible playback, interruption behavior, and live audio latency were not verified without credentials. The keyless fallback and simulated microphone-denial behavior were verified.
- No physical-device or human usability study was performed. The reviewer path was completed manually in-browser and by Playwright, but the two-minute target was not measured with an unfamiliar human participant.
- The local Git repository had no commits at packaging time. The source archive is a working copy without a commit identifier.

## Risks

- One run of the seven-test suite against the shared `make dev` servers timed out waiting for the chaos-state “Payments unavailable” label while the other six tests passed. The same test passed in the rebuilt Docker release suite. This is residual evidence of possible shared-dev-server timing or state flakiness, not a release-artifact failure.
- Live behavior varies with recognition, tool selection and the network. Check the [hosted results and device checklist](LIVE.md) before a live presentation.

## Release verification after the independent run

The implementation lead extracted the source ZIP into a clean directory and installed the locked dependencies. All 133 default backend tests passed. The one opt-in Chrome test also passed after building the frontend, bringing the total to **134**. The frontend passed **10** unit tests and the production build. Ruff and Compose configuration checks passed.

An isolated Vite and FastAPI pair from that copy passed **7/7** browser tests in 43.6 seconds, including the outage case that timed out on the shared development server. The pre-integration [benchmark verification](benchmark-verification.json) completed 260/260 Guided turns with a total p95 of 1,017.13 ms at 50 concurrent sessions. The opt-in voice test used generated microphone input and a simulated remote provider. It cannot measure room echo or an audible live response.

## Hosted adapter regression on December 14

After the provider fixes, the implementation lead exported the source again without credentials. All **138 backend tests** passed with the opt-in Chrome test enabled. This includes four new cases for unflagged, interim, unfinished and late-corrected input. All **10 frontend tests**, Ruff and the production build passed. The rebuilt keyless Docker service passed **4/4 smoke checks** and **7/7 Chrome tests in 40.7 seconds**. The [release load run](benchmark-release.json) recorded 260/260 successful Guided turns. A separate [hosted report](LIVE.md) covers real OpenRouter and Gemini connections with synthetic inputs.
