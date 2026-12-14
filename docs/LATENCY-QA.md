# Independent latency release QA

**Date —** December 14, 2026  
**Verdict —** **PASS for the frozen credential-free candidate. FAIL for the 1.2-second hosted target in the separate [provider run](LIVE.md).**

The final candidate was copied from Git-eligible workspace files to `/tmp/meridian-isolation-final.wiqm0t`. The private `.env`, dependency directories, databases, caches and build artifacts were absent. A credential-pattern scan found no OpenRouter key, Gemini key or private-key header. At the end of verification, all 99 runtime, test, script, lock and build files in scope still matched the verified snapshot. Their aggregate SHA-256 is `49a444494635c0bd0e5a5e5f096c3e81e8ba8f59206d2e548b55360272a84d1f`.

## Final independent gates

| Gate | Result |
| --- | --- |
| Frozen dependencies | `uv sync --frozen` and `pnpm install --frozen-lockfile` completed in the clean copy |
| Frontend unit tests | **13/13 passed** |
| Frontend production build | TypeScript and Vite build passed with 1,763 transformed modules |
| Backend and fake-microphone Chrome | `MERIDIAN_BROWSER_TEST=1 uv run --frozen pytest -q` passed **201/201** |
| Backend lint | Ruff passed for application, tests and scripts |
| Speech detector fixtures | All ten servicing questions and one deliberate mid-amount pause produced exactly one complete endpoint |
| Keyless API smoke | **4/4 passed**, including the changed $2,000 scenario and card review |
| Rejected hosted evidence | The strict reporter regraded the archived pre-isolation sample as **45/50** and exited unsuccessfully |
| Reviewer browser suite | Playwright passed **11/11 in 55.2 seconds** on isolated Vite and FastAPI ports |
| Process cleanup | Both isolated services exited cleanly after verification |

An earlier candidate check ran the backend before the frontend bundle existed. The optional Chrome test correctly failed its explicit `Build frontend first` precondition while the other 192 tests passed. The final isolation snapshot used the required release order and passed all 201 tests. This was a verifier command-order issue, not a product failure, and the green final run is the release result.

## Safety review

- The 200 ms speech-pause signal starts only turn-scoped, immutable account reads. The provider still receives an end-of-speech event after the conservative 320 ms quiet threshold. The mid-amount fixture proves that `two thousand … dollars` remains one utterance.
- Speculative reads are restricted to authenticated loan, payment or card snapshots. They are scoped to tenant, principal, session, customer, workflow, account, generation and session revision. Reuse is blocked by interruption, a changed account, workflow or session revision, an active chaos preset, a failed read or an age over 2.5 seconds. Policy data is never cached here.
- Action and policy paths always perform fresh reads. Speculation cannot create a proposal, action, OTP, receipt or state mutation. Interrupting a turn cancels unused reads and retires its generation.
- Gemini receives a compact copy of verified evidence. The full cards remain available to grounding and the browser. Tests preserve both comparison strategies, partial-data warnings, masked action terms and denial messages while excluding ledger identifiers, action identifiers, verification codes and stale actions.
- A provider tool call during the verified readback path now fails closed. Meridian rotates the provider stream, suppresses its claimed success audio and creates no pending action.
- Each voice turn accepts one servicing tool. A compound handler can still produce its documented cards. A replacement tool waits for the settled replacement transcript and must match it across read, projection and action-shaped tool categories. Partial replacement text can warm immutable reads. It cannot select the replacement tool or authorize a financial action.
- The hosted reporter recomputes the turn result from exact card sequence, generation, amount, strategy, interruption and audio evidence. An extra card or mismatched generation fails the turn even when an older log stored a positive pass flag.
- Slow-lookup feedback is driven by server-confirmed dependency status. The optional 90 ms tone is available only in push-to-talk while capture is closed. It uses a separate local audio path and is excluded from provider-audio timing. Interruption, reconnect, text entry and real response audio clear pending feedback.
- The hosted runner requires five complete ten-turn calls in order. It fails on missing evidence, audio before verified evidence, incorrect amounts or strategy, grounding warnings, replacement overlap, skipped turns, median or p95 latency misses and interruption latency above 300 ms.

## Limits

- This independent run used blank provider keys. It proves the local safety, fallback, browser and measurement contracts. It does not prove the 1.2-second hosted latency target.
- The [pre-isolation hosted sample](voice-before-isolation.jsonl) contained all 45 primary card results and five USD clarifications but only **45/50** exact-intent turns. The strict reporter rejects it. The release lead owns fresh provider evidence and reports it separately in [LIVE.md](LIVE.md).
- Physical microphone quality, room echo, audible playback onset and unfamiliar-human usability still require device acceptance.
- Docker, hosted Gemini/OpenRouter trials and the fresh concurrency benchmark are owned by the release lead and must be reported separately against the same source candidate.

