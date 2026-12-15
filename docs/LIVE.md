# Live provider acceptance

## December 14, 2026 · post-audit voice latency & silent-turn fixes (pending host-shell rerun)

Three targeted fixes were implemented and unit-tested (`207/207` backend + fake-mic Chrome tests, `20/20` frontend tests) directly addressing the two hosted acceptance defects recorded below:

1. **Bounded speech output, thinking only where supported (`backend/app/voice/gemini_live.py`):** Sets `temperature=0.2` and `max_output_tokens=256`. `ThinkingConfig(thinking_level=MINIMAL)` (env `GEMINI_THINKING_LEVEL`) is sent **only** to models that accept it (`gemini-4-live`, `gemini-3.8-live-extended-thinking`). **Correction (Dec 14, Cloud Run):** the first deploy also sent it to the default `gemini-3.8-live`, which rejects setup with close code `1007` ("Thinking level is not supported for this model"), so every call failed with "Voice is unavailable." An in-Cloud-Run setup matrix confirmed the cause; the allowlist fix restored setup, and setup failures are now logged with the provider reason.
2. **In-session recovery for silent post-tool turns (`backend/app/voice/session_controller.py`):** When Gemini sends `turn_complete` with zero PCM bytes after receiving a verified tool response, the controller now issues one fail-closed readback on the same open Live connection (rejecting any unexpected tool call) instead of terminating the call. Only a second consecutive silent turn falls back to verified text and `unavailable`.
3. **Settled read-only transcript stability guard (`backend/app/voice/session_controller.py`):** Shortens `transcript_wait` from `800 ms` to `150 ms` once speech has ended (`420 ms` post-speech VAD) *only* for grammatically complete read-only projections with explicit USD markers and read-only replacement turns matching the called tool. Financial actions and bare-digit/ambiguous transcripts keep the full `800 ms` guard.

> **Verification status:** Outbound `wss://` was rejected (`HTTP 403`) by the local sandbox proxy, so these three fixes are verified in automated unit and fake-microphone browser tests but **have not yet been re-measured against hosted Gemini Live**. Run the [hosted checks](#hosted-checks) from your host terminal to capture updated 5-call measurements before submission. The pre-fix hosted numbers below remain the latest measured hosted evidence.

## December 14, 2026 · voice latency release (pre-fix baseline)

**Hosted acceptance failed.** The [five-call test](voice-latency.jsonl) stopped on question two of call three. Meridian returned the correct $5,000 card at 1,954 ms, but no reply audio arrived before the connection closed. The verified text fallback is covered by a [dedicated test](../backend/tests/test_voice_controller.py). The trace does not distinguish a silent provider response from a stall. No approval, OTP or payment was attempted.

**21 of 22 turns passed on that run.** The 21 spoken replies had a median of 2,533 ms and a p95 of 6,845 ms. The slowest card took 6,007 ms. Both interruption flushes were within 300 ms, but the sample did not reach five. The [offline command](#repeatable-checks-without-credentials) exits with status 1. The zero-audio turn is a failed request and has no first-PCM measurement.

### Additional evidence on the same build

The [remaining 28 diagnostic turns](voice-followup.jsonl) ran in separate calls of 10, 10 and 8. The original failure remains in the 50-attempt total. These calls cannot complete the original consecutive five-call test. Timings below pool all measured events from both files for diagnosis. They use nearest-rank p95.

| Observed event | Count | Median | p95 | Maximum | Target |
| --- | ---: | ---: | ---: | ---: | --- |
| First reply PCM | 49 | 2,527 ms | 6,332 ms | 7,921 ms | Median ≤1,200 ms and p95 ≤2,000 ms |
| Verified card | 46 | 1,534.5 ms | 5,186 ms | 6,007 ms | All ≤3,000 ms |
| Replacement start to flush | 5 | 174 ms | 251 ms | 251 ms | All ≤300 ms |

**49 of 50 attempts passed the functional checks.** All 50 returned the intended card sequence or USD clarification. No extra cards, wrong checked amounts or grounding warnings were observed. The checks cover structured amounts and formatted figures. They cannot verify every spoken claim. No replies reached first PCM within 1.2 seconds. Three cards exceeded three seconds. The five interruption times were 139, 174, 148, 204, 251 ms.

### Interpreting the result

Median time from sending the speech boundary to a tool request was 825.9 ms. Local dispatch took 40.8 ms. The interval from sending the verified result to receiving the first reply audio took 712.8 ms. Provider intervals include transport time. On the first call's term reduction, 5,400 of 6,007 ms elapsed waiting for a tool request after the speech boundary. Faster local calculations alone cannot close the gap.

The earlier 30-turn checkpoint measured a 2,128 ms audio median and a 4,108 ms p95. A separate ten-turn rerun of that build on the same day measured a 2,631 ms median. Different session conditions, a missing response and unequal samples prevent a causal end-to-end speed claim. For the interview, start the comparison in text, ask for the changed amount by voice and show the verified card while speech is pending. End the call and use the text composer if audio drops.

## Where the time goes

The hands-free clock starts when the last synthetic audio frame ends. The first result card and first response PCM are timed at the WebSocket client. Each interruption starts at the first replacement frame and ends on receipt of the gateway flush. Card and speech clocks restart at the end of the replacement question. No local tone, progress message, partial transcription or abandoned audio counts as a reply. Setup is separate.

The gateway records when it finishes sending the speech boundary, receives a function call, finishes checking the transcript, dispatches the tool and receives the first PCM after sending the verified result. The stages can overlap. Medians from different stages cannot be added to reconstruct median end-to-end latency.

### Controlled backend comparison

I replayed the same three requests five times on each build. Every request used a fresh synthetic session. The harness injected a tool call 500 ms after an unflagged transcript and fixed the loan, payment and policy delays at 250, 600 and 40 ms respectively. The timer ended when the verified response was queued for Gemini. The test used an in-process HTTP transport. It excluded the network, speech detection, provider generation and playback.

| Median time to verified tool response | Previous build | Current build | Saved |
| --- | ---: | ---: | ---: |
| Last payment | 1,108 ms | 604 ms | 503 ms |
| Failed payments | 1,105 ms | 604 ms | 501 ms |
| $2,000 projection | 1,559 ms | 846 ms | 713 ms |

All 15 paired answer strings matched by SHA-256. Differences use unrounded medians. See [individual measurements and diagnostic runs](voice-diagnostics.json).

### What changed and what stayed protected

- A 200 ms cutoff split an amount during testing. Meridian now uses that pause as an early hint for immutable reads and keeps 320 ms of quiet after detector hangover to end a hands-free turn. The production detector passed all 11 offline fixtures, including a 320 ms pause inside an amount. Endpoints landed 420–440 ms after synthetic speech ended.
- One turn can warm the authenticated account's immutable snapshots. The same reads cannot approve an action. Policy and service requests stay fresh. A read-only projection can overlap the 800 ms transcript stability check with planning. A correction restarts that window. Financial actions keep the full wait.
- Gemini receives a smaller verified response. The browser keeps the full evidence. Both model pilots missed a required lookup once in ten turns. The current build withholds unsupported responses for five recognized read-only intents, repeats the lookup and requests a verified readback. An unexpected tool during readback stops that stream.
- A slow dependency can display a single progress message after about 500 ms. With push-to-talk and capture closed, an optional 90 ms tone can accompany the message. Neither feature speeds up provider speech.

### Why the first 50-turn run was rejected

[The original log](voice-before-isolation.jsonl) has 50 primary answers, but the original verifier accepted extra cards. Regrading with the stricter reporter gives **45/50**. In calls three and five, both the comparison and the changed amount also included a payment explanation. Call four showed payment history alongside payoff eligibility after interruption. The old log cannot identify the provider call that caused this. The run recorded a 2,290.5 ms median and 4,395 ms p95 to first PCM. One card took 3,741 ms. One flush took 696 ms.

The gateway now accepts one servicing tool per voice turn. A compound question can still produce two cards through one handler. A replacement tool must match the settled replacement question. The new reporter checks the exact card sequence, amount, strategy, interruption and generation data. It rejects extras even in earlier logs that stored a positive pass flag. Run `uv run --frozen python ../scripts/voice_trials.py --report ../docs/voice-before-isolation.jsonl` from the backend directory to reproduce the rejection.

### Cross-channel checks

OpenRouter passed 20/20 text checks with a 1,744.1 ms median total time. The text run preceded the final voice-only changes. In Chrome before the last tool-selection changes, both hands-free and push-to-talk changed a typed $5,000 comparison to $2,000 by synthetic voice, showed $404.40 in savings, retired the prior request controls, scheduled playback and returned to idle without page errors. Scheduling took 0.3 ms from PCM receipt in both runs. Speakers were muted. No financial action was approved.

A separate ten-question push-to-talk trial on the pre-isolation build passed all ten primary and exact-card checks. The scripted button release removed the hands-free silence wait. The first PCM median was still 2,138.5 ms. The one replacement flush took 1 ms. This is a diagnostic with synthetic button timing and a different provider session. It cannot establish a reliable speedup or an audible interruption guarantee.

See the [independent keyless QA report](LATENCY-QA.md), [architecture](ARCHITECTURE.md) and [Guided benchmark](PERFORMANCE.md). Earlier trials and incomplete diagnostic runs are separate from the release gate.

## Earlier 30-turn checkpoint

**Gemini Live passed 30/30 synthetic turns in three consecutive calls.** Each call ran ten questions on one connection without retries. First audio data arrived after a median of 2.128 seconds. **All 30 missed the 1.2-second goal.** All 27 expected result cards arrived within three seconds. The other three turns required a spoken USD clarification without a calculation.

| Call | Passed | Setup | Median to card | Median to first audio data | First audio range |
| --- | --- | ---: | ---: | ---: | ---: |
| 1 | 10/10 | 469 ms | 1,416 ms | 2,122.5 ms | 1,588–4,108 ms |
| 2 | 10/10 | 838 ms | 1,453 ms | 2,007.5 ms | 1,645–3,362 ms |
| 3 | 10/10 | 339 ms | 1,735 ms | 2,499 ms | 1,510–4,322 ms |

The client clock starts at the end of each synthetic question. On turn six the client interrupts a slow payment lookup with an early payoff question and restarts the clock at the end of that replacement question. It discards audio and evidence from the abandoned response. Overall card p95 was 2,395 ms. First PCM p95 was 4,108 ms. These observations measure arrival at the WebSocket client. Human listening, speaker echo and audible interruption latency still need a device test.

The runner checks turn completion, audio, expected cards, the change from $5,000 to $2,000, the $1,000 shorter-term strategy, interruption and currency clarification. There were zero grounding warnings. That check compares formatted currency and percentages and cannot assess every spoken claim. See [per-turn results](hosted-release.json) and the [separate Guided benchmark](PERFORMANCE.md).

**OpenRouter passed 20/20 streamed text checks** across two sets of ten synthetic loan and card turns. The first useful evidence took a median of 1,479.9 ms. Total time ranged from 1,157.3 to 1,981.2 ms with a median of 1,480.3 ms. Every response had the expected evidence and Live mode. The deterministic parser has priority for recognized commands, so this measures end-to-end behavior.

**Chrome passed the text-to-voice handoff** in hands-free and push-to-talk modes with hosted providers. A spoken $2,000 follow-up superseded a typed $5,000 comparison. The old request controls disappeared, playback began, End returned to idle and Chrome recorded zero page errors. Input came from a synthetic microphone file with speakers muted. No payment or approval was submitted.

## What changed after earlier failures

- The [earlier trials](live-trials.json) include OpenRouter fallback, incomplete transcripts and interrupted voice turns. A further diagnostic in the [release data](hosted-release.json) shows an unexpected provider interruption on question two. These runs used different settings and are excluded from the final three-call sample.
- The text adapter requests a single tool and validates its result. The voice gateway uses the v1beta Live endpoint. It allows a short window for transcript corrections and checks the amount and currency before acting on a calculation.
- The gateway now uses server-side WebRTC voice activity detection with explicit speech boundaries. It requires 60 ms of detected speech, retains a 200 ms buffer and closes the turn after 320 ms of quiet following detector hangover. Push-to-talk uses explicit button events. The harness now reports an unexpected interruption immediately and fails if any requested turn fails or is skipped.
- For a live review, start with the typed comparison and a spoken follow-up. If voice stalls, end the call and continue in the text composer. The hosted sample is too small to estimate a production success rate.

## Repeatable checks without credentials

1. Run `make test` to install dependencies, run backend and frontend tests and build the Vite bundle.
2. With desktop Chrome installed, run `cd backend && MERIDIAN_BROWSER_TEST=1 uv run pytest -q tests/test_voice_browser.py`. A headless browser uses a fake microphone with speaker output muted. The test verifies 640-byte frames, interrupts a slow payment read, changes intent to early payoff and checks that the abandoned tool never replies.
3. On macOS with ffmpeg and the system speech synthesizer, `cd backend && uv run python ../scripts/voice_trials.py --dry-run` runs the production endpoint detector against ten synthetic questions and one split-amount fixture. Each should produce one endpoint.
4. Grade the stored release sample locally with `cd backend && uv run --frozen python ../scripts/voice_trials.py --report ../docs/voice-latency.jsonl`. A nonzero exit indicates a failed gate, even when the functional checks pass.

## Hosted checks

These commands send only the prepared synthetic prompts to configured providers and can incur usage charges. Put the appropriate keys in the project root .env and restart `make dev`. Override OPENROUTER_MODEL and GEMINI_MODEL if your account requires different supported models. Defaults are `openai/gpt-4.1-mini` and `gemini-3.8-live`. A configured key does not guarantee model access.

Run from the backend directory while the server is listening on port 8000.

```bash
uv run python ../scripts/smoke.py --live
uv run python ../scripts/voice_trials.py --live --count 10 --runs 5 > /tmp/meridian-voice.jsonl
uv run python ../scripts/voice_trials.py --report /tmp/meridian-voice.jsonl
```

The first command requests 20 text turns, checking the evidence and provider mode. Two consecutive degradations stop the run. The second streams synthetic 16 kHz microphone input through the gateway. It reports setup and first received PCM relative to synthetic audio end. The interruption trial changes intent during a deliberately slow payment lookup. Inspect every pass flag, skipped case and grounding warning. The third command grades the full sample offline. Keep failed and incomplete trials. Save only timings and categorical results.

## Audible acceptance

Use an isolated synthetic session and headphones. Start a call, ask why the payment changed, compare $5,000, type the $2,000 follow-up, and ask the assistant to repeat the revised options. Interrupt a slow lookup, then request the revised prepayment. Confirm on screen, enter the inbox code privately and check that only the correct ticket is read once. Repeat with laptop speakers and then push-to-talk. Check that the assistant never hears its own voice as a new request.

For each observation note device, model, end of speech, first audible reply, first verified answer, interruption onset and audible stop. Browser scheduled time starts at the first tagged turn event. It is a software metric. Report sample count, individual values, median and range separately from audio playback judgments. Targets of 1.2 seconds to first speech, 3 seconds to a tool answer and 300 ms for interruption remain hypotheses until measured.
