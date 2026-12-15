# Independent release QA · earlier build

See the [latest QA evidence](FINAL-QA.md) for the subsequent voice recovery release.

**Date:** December 14, 2026  
**Verdict:** **PASS for the credential-free local release. PARTIAL for physical audio and hosted-provider acceptance.**

The final source was exported to `/tmp/meridian-final-qa.60iZv2` using only Git-eligible files. The private `.env`, dependency directories, caches and `.agent-tools` were absent. A byte comparison found no eligible source changes between that snapshot and the workspace at the end of verification.

## Release evidence

| Gate | Independent result |
| --- | --- |
| Locked install | `make install` completed from `uv.lock` and `pnpm-lock.yaml` in the clean snapshot |
| Backend and simulated voice | `MERIDIAN_BROWSER_TEST=1 uv run --frozen pytest -q` passed **159/159** |
| Backend lint | `uv run --frozen ruff check app tests ../scripts` passed |
| Frontend unit tests | `pnpm test` passed **10/10** across three files |
| Frontend production build | `pnpm build` succeeded with 1,762 transformed modules and a 92.95 kB gzip application bundle |
| Keyless API smoke | `scripts/smoke.py` passed **4/4** loan and card checks, with a 248.5 ms median in this run |
| Reviewer browser suite | Playwright passed **10/10 in 54.1 seconds** against isolated Vite and FastAPI processes |
| Hardened load evidence | `benchmark-hardened.json` matches the shipped Python/YAML digest and records **260/260** Guided turns, zero errors and 1,005.11 ms total p95 at 50 sessions |
| Focused domain and safety checks | Next payment, release safety, interview drills, ActionGuard, journeys and resilience passed **43/43** in the first clean snapshot |
| Documentation integrity | All local Markdown links resolved in the clean snapshot |

The browser suite completed the first-time reviewer guide without typing, the `$5,000` to `$2,000` comparison, keyboard review, incorrect then correct OTP, receipt recovery after a lost response, card dispute, outage recovery, customer switching, compact layouts, microphone denial and reconnect-to-text fallback.

## Direct contract checks

An isolated keyless API returned `401` for an unauthenticated account snapshot. The Marcus question “What's my next EMI?” returned one read-only `Next payment` card with a `$795.39` scheduled payment and `$830.39` total due. It created no pending action, stayed in Guided mode and disclosed that the exact due date is unavailable.

The final suite also covers session expiry revalidation before action commit, scoped action access, idempotent confirmation, split-code and email masking in WebSocket transcript events, post-audio stall recovery, WebRTC voice activity detection, unexpected provider interruption and strict amount/currency checks.

## Earlier observation

The first clean snapshot produced one missed `speaking` assertion in the opt-in fake-microphone Chrome test while 150 other backend tests passed. An immediate isolated rerun passed. The finalized VAD implementation then passed the full **159-test** suite in the second clean snapshot. The final result is green, while this earlier race remains useful historical evidence for watching voice timing.

## Gaps and limits

- This independent run intentionally used blank provider keys. Hosted OpenRouter and Gemini results are recorded separately in [LIVE.md](LIVE.md).
- Physical microphone quality, speaker echo, audible interruption latency and unfamiliar-human usability were not independently exercised.
- Docker and Cloud Run execution were outside this independent run. The implementation lead owns those release checks.
- The workspace has no commit identifier. The verified handoff is a clean file snapshot rather than a commit-addressed release.
- A passing local suite does not validate 1,000 concurrent conversations. The scaling section remains architecture and capacity planning.

