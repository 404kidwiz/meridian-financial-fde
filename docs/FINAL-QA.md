# Meridian release checks · December 15, 2026

**Use the [guided walkthrough](PANEL.md) as the dependable interview route.** Live voice can demonstrate a follow-up on the same account. It still misses the 1.2-second audio goal. The browser checks below used synthetic speech and no room microphone.

## December 15 · English welcome and speaker playback

**What changed.** After authentication, the browser plays one short English welcome with the mic closed. Wait for **Listening**. In the default mode, the mic stays closed through gaps in speech, queue drain and a 300 ms echo tail. **Stop** ends a reply. To interrupt by speaking, use headphones and turn on **Interrupt by voice**. Both the welcome and the clarification are fixed, synthetic audio clips. The assistant uses Gemini Live for account answers.

**Browser replay.** BrowserOS Neo used synthetic audio through the local server and real Gemini Live. Speech injected during the greeting and reply sent zero mic frames during protected playback. A separate “¿Qué?” while listening produced an English clarification. The next payment question received an English answer without a new session. A separate call with voice interruption enabled stopped one reply and returned early-payoff eligibility. These tests check software playback and capture. They cannot measure what a listener hears on a particular laptop.

**Regression suite.** 312 backend tests, 95 frontend tests, 22 browser checks and four keyless API smoke checks passed. The suite covers interrupted playback, partial transcripts, calls that arrive before transcription, stale provider audio and the next question after a clarification.

**Live timing.** Ten synthetic questions passed the content and audio checks via the local gateway. Median time from the end of input to the first response audio was 1,595.5 ms. Nearest-rank p95 was 2,660 ms. All nine expected cards arrived within 1,268 ms. A replacement question triggered the local interruption signal in 44 ms. The timing excludes the greeting, device output and room acoustics. The sample is small and the 1,200 ms first-audio goal remains open.

| Retest | First audio (ms) | Card (ms) |
| --- | ---: | ---: |
| explain | 2,215 | 887 |
| compare | 2,660 | 1,138 |
| change | 1,388 | 1,003 |
| latest | 1,509 | 1,127 |
| history | 1,682 | 910 |
| interrupt | 1,898 | 1,268 |
| payoff | 1,503 | 961 |
| shorter | 1,448 | 1,100 |
| fees | 1,371 | 945 |
| currency | 2,265 | — |

## December 15 baseline · application `8b2fc32`

**Local checks.** 301 backend tests (including opt-in Chrome capture), 91 frontend tests and 21 browser tests passed. Ruff, the production build, keyless Docker startup and four API smoke checks passed. The [Guided text benchmark](PERFORMANCE.md) passed 260/260 turns. Total p95 at 50 sessions was 968.34 ms.

**Recovery checks.** Ten rapid customer and product changes completed without snapshot errors. An injected outage showed an error and recovered on retry. A failed switch to Elena retried the requested customer. A delayed card snapshot kept the dispute shortcut disabled until the account was ready. A full outbound queue during verification now preserves the pending ticket for a single readback on recovery. Buffered microphone frames are discarded across mute, typing, reconnect, push-to-talk and verification boundaries.

**Hands-free audio.** Synthetic playback with six leakage levels and three delays triggered 0/18 false interruptions after the fix, down from 6/18. All 18 mixes with speech preserved caller onset. Eight speech starts from 20 to 300 ms after playback also retained their onset. A second sweep covered 210 consecutive replies, 210 legitimate interruptions and 56 end-of-playback starts. These bench tests exclude speaker hardware, room acoustics and browser echo cancellation.

**Live Gemini.** One call used ten synthetic questions through the local WebSocket gateway. All ten passed the automated content and audio checks. Median first PCM was 1,834 ms and nearest-rank p95 was 5,395 ms. No turn met 1,200 ms. All nine expected cards arrived within 1,304 ms. The currency prompt requested USD without a card. The client received the local interruption signal 46 ms after sending replacement input. That timing excludes speaker output. Run `scripts/voice_trials.py --live` with the [local setup](LIVE.md) to repeat the call.

| Trial | First audio (ms) | Card (ms) |
| --- | ---: | ---: |
| explain | 2,244 | 1098 |
| compare | 3,886 | 1304 |
| change | 1,819 | 1079 |
| latest | 1,645 | 1127 |
| history | 1,590 | 996 |
| interrupt | 1,849 | 1260 |
| payoff | 5,395 | 1284 |
| shorter | 1,698 | 1099 |
| fees | 1,523 | 1032 |
| currency | 2,402 | — |

**BrowserOS Neo with live providers through the local server.** The guided tour verified both loan comparisons, cancellation, a USD clarification, Elena’s four-of-six restriction and the $489 card transaction. A separate run checked all six text streams for exactly one completion apiece. All 40 account snapshots succeeded during rapid switching. Two synthetic calls verified the $2,000 follow-up and an interruption to check early payoff. No ticket was created in these browser sessions.

**What failed before the final run.** A denied microphone could leave the message box unfocused during initial load. After the fix, the isolated test passed three times and passed again in Docker. One earlier Chrome test printed success but timed out on process exit. Both subsequent full backend runs finished normally with the original timeout.

The following December 14 measurements are historical. The recording predates this release.

## Historical submission retest

Historical December 14, 2026 application commit `0c5be70` passed 35 of 35 automated live checks. [Per-turn measurements and earlier diagnostic failures](voice-submission.json) cover three overlapping calls to real Gemini Live through the local server. The comparison below separates the standard mix from the extra currency checks.

| Call | Verified turns | First audio median / p95 | Cards within 3 seconds |
| --- | ---: | ---: | ---: |
| Standard ten questions, including interruption | 10/10 | 2.47 / 6.92 s | 8/9 |
| Currency corrections, first call | 12/12 | 3.20 / 4.40 s | 7/7 |
| Currency corrections, second call | 13/13 | 2.51 / 5.91 s | 8/8 |
| All three calls | 35/35 | 2.84 / 5.91 s | 23/24 |

The standard call interrupted the slow lookup in 43 ms, measured from replacement input dispatch to local `interrupt_flush`, with no acoustic or echo-cancellation guarantees. First audio measures the end of synthetic input to the first non-silent PCM at the client. No turn met 1.2 seconds. The median local dispatch was 30 ms across all three calls. The gateway holds the short USD question for transcript validation, which can delay playback. These overlapping calls deliberately oversample currency corrections. The earlier ten-minute endurance test below used a different build and question mix.

**What the checks prove.** Ten additional spoken ₹20,000 questions each requested USD without an estimate or a proposal. Each explicit $2,000 correction retained the shorter-term preference and matched both expected savings figures of $404.40 and $206.56. The mixed bill and ₹50,000 question showed only the verified payment breakdown and asked for USD by voice. A separate four-turn live OpenRouter check verified the rate and fee, blocked a bare number, then accepted an explicit USD correction. No request was prepared in these tests.

**What failed during development.** A repeated USD correction produced speech without a new calculation. A second run asked for the strategy again after the customer had chosen a shorter term. The gateway now withholds unsupported answers to explicit projections and rechecks the settled transcript. A model default cannot replace a customer’s strategy during a currency correction. An independent test injected a made-up $240 conversion after a valid tool call. The gateway withheld the transcript and PCM and displayed the verified USD question. This protection depends on the provider’s transcript. It cannot certify every spoken word.

**How to read the data.** The standard call uses the [ten synthetic questions](../scripts/voice_trials.py) in order. The additional calls pair the same rupee question with “What if I pay two thousand US dollars instead?” and include other read-only questions between pairs. The corrected amount is 200,000 cents and the expected strategy is `reduce_term` in those calls. The original ten-question script expects both options after its separate $5,000 comparison. The file records all 35 final turns, plus summary counts and the two failed turns from the development probes. It omits audio, transcripts, session identifiers and credentials. Percentiles use nearest rank.

**Historical clean checkout (`0c5be70`).** The isolated clone passed 298 backend tests plus the separately enabled Chrome capture test (299 total), all 40 frontend unit tests, type checking, production build and Ruff lint and format checks. A new keyless Docker volume passed four API checks and 20 Chrome tests, then was removed. The independent reviewer reran 160 focused tests and repeated the transcript timing check five times. The 350 ms assertion now measures transcript readiness separately from the simulated connector delay.

**Audio setup.** [Check audio in BrowserOS Neo](screenshots/neo-check-audio.jpg) detected a synthetic signal and released its track after eight seconds. Automated tests also covered denial, late permission, Escape and local tone playback without opening a call. Room echo, hardware quality and headset versus laptop speaker playback still require a physical rehearsal.

### Historical preview verification (`0c5be70` · `00008`)

All 81 files supplied to Cloud Build matched historical commit `0c5be70` byte for byte. That December 14 revision `meridian-demo-00008-raf` in `us-west1` passed loan, card and mixed currency text checks before receiving 100% of traffic (superseded by December 15 baseline `c2c2138` on revision `meridian-demo-00009-s6x` at 100% traffic). A request for operator access returned servicing permissions only. The trace endpoint returned HTTP 403. On the candidate, the payment explanation, $5,000 comparison and $2,000 correction all passed the live voice checks. Their first audio arrived at 2,768, 2,331 and 1,693 ms respectively.

On the [public preview](https://meridian-demo-k3trjsynja-uw.a.run.app/), OpenRouter passed the same text checks after promotion. [BrowserOS Neo](screenshots/neo-usd-correction.jpg) then used a temporary synthetic input in the live browser. The first turn asked for USD after a ₹20,000 question. The $2,000 correction showed three months saved, $404.40 in projected interest savings for a shorter term and $206.56 for the lower payment. The browser scheduled 2.39 and 5.05 seconds of reply audio with a non-silent signal through a running 48 kHz context and returned to Listening each time. The call was ended and the page reloaded to remove test instrumentation. No financial request was submitted.

## Earlier recovery release (historical)

### What failed in BrowserOS Neo

The initial call played the payment explanation, then showed the correct $2,000 card and “Audio unavailable for this reply.” The controller recorded a stall after the result. No second reply reached Web Audio. This demonstrates a software failure independent of a speaker. It cannot identify what happened on a different physical call.

[Before](screenshots/neo-repro.jpg) · [After forcing the stall again](screenshots/neo-fixed.jpg) · [Recovery implementation](../backend/app/voice/session_controller.py) · [Browser safeguards](../frontend/src/lib/voiceClient.ts)

- **Delayed recovery.** With a 40 ms watchdog and a deliberately slow 10-second provider teardown, browser flush took 10,044 ms before the change and 44 ms after. These are simulated recovery measurements. The normal eight-second stall timeout is unchanged.
- **Recovery under fault.** A local test harness withheld the second provider response after accepting the verified result. On a fresh Gemini connection, the same browser call scheduled another 7.98 seconds of audio. The trace showed two original results and one readback. The answer kept three months saved and a $707.13 lower-payment option. The projection retained $404.40 savings for a shorter term. The call returned to Listening.
- **Ordinary call.** The unmodified local server delivered both answers. Neo scheduled 5.68 and 5.22 seconds of 24 kHz audio through a running 48 kHz context. There were no observed scheduling gaps over 50 ms within either answer. Mute, unmute, switching push-to-talk and ending a call also passed in the recovery rehearsal.
- **Safety.** A partial response is interrupted instead of repeated. A failed fresh setup can finish as verified text. No microphone input, tool execution or approval is replayed. Simulated tests cover a canceled lookup, verification during recovery, stale audio and absent or mismatched generation markers.

### Verification

| Check | Result |
| --- | --- |
| Backend | 275 passed including the opt-in Chrome capture test. Ruff passed for the API, tests and scripts. |
| Frontend | 40 tests passed. TypeScript and the production Vite build passed. |
| Keyless Compose | Four API checks and all 15 Chrome journeys passed. The first private staging copy exposed a file permission issue. The image now makes packaged code, manifests and assets readable to its non-root user. |
| Reviewer usability | Five flows completed at 1024 × 720 and 1440 × 900. The compact review controls fit on screen. Ticket status distinguishes a request from a change in principal. |
| Live change | A disposable policy change, a new read journey and a verification threshold change were rehearsed independently. See [five drills](INTERVIEW.md). |
| Existing load sample | [260 Guided turns](benchmark-call-audit.json) completed without errors. At 50 sessions total p95 was 946.80 ms. This tests HTTP servicing, excluding hosted speech. |

The simulated Chrome test initially timed out intermittently. Frame traces showed that Chrome's repeating fake microphone could trigger further speech while the replacement lookup was active. A deterministic two-burst WAV now runs through Chrome's actual capture, worklet, detector and gateway. The new test passed four consecutive runs and the full suite.

### Continuous live calls

The local runs used one authenticated client socket per attempt, real Gemini Live, macOS synthetic speech and a separate local data store. The ten [trial questions](../scripts/voice_trials.py) repeated three times at 21-second intervals. A slow payment lookup was deliberately interrupted once per cycle. [All attempts and region data](voice-recovery.json) include failures. First audio is the time from the end of the synthetic input to the first non-silent PCM packet at the client.

| Attempt | Connected | Strict passes | First audio median / p95 | What happened |
| --- | ---: | ---: | ---: | --- |
| Before, first call | 253 s | 11/12 | 2.09 / 6.71 s | Controller interrupted a stalled comparison and the probe ended. |
| Before, second call | 619 s | 29/30 | 2.26 / 4.41 s | One partial answer, then a provider reconnect. The median includes its first packet. |
| After | 620 s | 28/30 | 2.25 / 5.04 s | Audio on all 30 turns. One ready event, no reconnects or text fallbacks. Two USD clarification checks failed. |

On the final run all 27 evidence-bearing turns passed the content checks. Of those, 24 cards arrived within three seconds. Interruptions flushed in 47, 42 and 44 ms. No turn met the 1.2-second target. The transcript heuristic rejected two of the three rupee clarifications. Neither produced a financial card or action. The endurance log omits transcripts, so it cannot distinguish a wording mismatch from a model error. Three separate follow-up probes explicitly asked for USD, including one after the payoff, shorter-term and fee questions. They do not change the original result.

### Cloud Run and live browser

The [preview](https://meridian-demo-k3trjsynja-uw.a.run.app/) received 100% of traffic on revision `meridian-demo-00006-kit` after candidate checks. The service retained the configured origins, runtime identity, secret references, capacity settings and affinity. The [preview limits](DEPLOY_GCP.md#shared-review-preview) are enabled. Authentication requesting operator privileges returned servicing access only, and trace access returned HTTP 403. Loan and card questions returned verified Live results both before and after promotion.

The same container digest served three read-only questions per region, with synthetic input streamed from the same Mac. Times are in milliseconds. Both regions passed all three evidence and audio checks.

| Region | Payment explanation | $5,000 | $2,000 | Median |
| --- | ---: | ---: | ---: | ---: |
| us-west1 | 4,333 | 2,415 | 1,707 | 2,415 |
| us-east4 | 6,959 | 4,429 | 1,690 | 4,429 |

The sample is too small to establish a regional advantage. We retained the existing west service and removed the temporary private east service.

[BrowserOS Neo on the public preview](screenshots/neo-preview.jpg) scheduled 5.65 and 6.92 seconds of audio and returned to Listening after each answer. The browser showed $830.39 due and three months saved for an extra $2,000. The other option lowered the regular payment to $707.13. The test used a temporary Web Audio microphone source, then ended the call and reloaded the page. It does not establish room echo cancellation, physical microphone quality, headphone or speaker output, or correctness of every spoken word.

A separate public rehearsal started from **Start guided demo**. The $5,000 card showed $908.90 and $516.40 in projected savings. In the same session a synthetic push-to-talk follow-up changed the amount to $2,000. Neo scheduled 8.14 seconds of audio, both savings values updated to $404.40 and $206.56, and the guide showed **Step 2 of 3** with **Prepare request** available. No request was submitted. Both Neo pages were idle after test instrumentation was removed.

A clean clone of application commit `607ec7f` matched all 80 files supplied to Cloud Build. The clone passed `make test` (274 backend tests, one opt-in skip, 40 frontend tests and a production build), followed by the separately enabled Chrome test. The clean keyless Docker run passed four API checks and all 15 browser journeys. Its disposable data volume was removed.
