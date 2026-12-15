# Meridian release checks · December 14, 2026

**Use the [guided walkthrough](PANEL.md) as the dependable interview route.** Live voice can demonstrate a follow-up on the same account. It still misses the 1.2-second audio goal. The browser checks below used synthetic speech and no room microphone.

## What failed in BrowserOS Neo

The initial call played the payment explanation, then showed the correct $2,000 card and “Audio unavailable for this reply.” The controller recorded a stall after the result. No second reply reached Web Audio. This demonstrates a software failure independent of a speaker. It cannot identify what happened on a different physical call.

[Before](screenshots/neo-repro.jpg) · [After forcing the stall again](screenshots/neo-fixed.jpg) · [Recovery implementation](../backend/app/voice/session_controller.py) · [Browser safeguards](../frontend/src/lib/voiceClient.ts)

- **Delayed recovery.** With a 40 ms watchdog and a deliberately slow 10-second provider teardown, browser flush took 10,044 ms before the change and 44 ms after. These are simulated recovery measurements. The normal eight-second stall timeout is unchanged.
- **Recovery under fault.** A local test harness withheld the second provider response after accepting the verified result. On a fresh Gemini connection, the same browser call scheduled another 7.98 seconds of audio. The trace showed two original results and one readback. The answer kept three months saved and a $707.13 lower-payment option. The projection retained $404.40 savings for a shorter term. The call returned to Listening.
- **Ordinary call.** The unmodified local server delivered both answers. Neo scheduled 5.68 and 5.22 seconds of 24 kHz audio through a running 48 kHz context. There were no observed scheduling gaps over 50 ms within either answer. Mute, unmute, switching push-to-talk and ending a call also passed in the recovery rehearsal.
- **Safety.** A partial response is interrupted instead of repeated. A failed fresh setup can finish as verified text. No microphone input, tool execution or approval is replayed. Simulated tests cover a canceled lookup, verification during recovery, stale audio and absent or mismatched generation markers.

## Verification

| Check | Result |
| --- | --- |
| Backend | 275 passed including the opt-in Chrome capture test. Ruff passed for the API, tests and scripts. |
| Frontend | 40 tests passed. TypeScript and the production Vite build passed. |
| Keyless Compose | Four API checks and all 15 Chrome journeys passed. The first private staging copy exposed a file permission issue. The image now makes packaged code, manifests and assets readable to its non-root user. |
| Reviewer usability | Five flows completed at 1024 × 720 and 1440 × 900. The compact review controls fit on screen. Ticket status distinguishes a request from a change in principal. |
| Live change | A disposable policy change, a new read journey and a verification threshold change were rehearsed independently. See [five drills](INTERVIEW.md). |
| Existing load sample | [260 Guided turns](benchmark-call-audit.json) completed without errors. At 50 sessions total p95 was 946.80 ms. This tests HTTP servicing, excluding hosted speech. |

The simulated Chrome test initially timed out intermittently. Frame traces showed that Chrome's repeating fake microphone could trigger further speech while the replacement lookup was active. A deterministic two-burst WAV now runs through Chrome's actual capture, worklet, detector and gateway. The new test passed four consecutive runs and the full suite.

## Continuous live calls

The local runs used one authenticated client socket per attempt, real Gemini Live, macOS synthetic speech and a separate local data store. The ten [trial questions](../scripts/voice_trials.py) repeated three times at 21-second intervals. A slow payment lookup was deliberately interrupted once per cycle. [All attempts and region data](voice-recovery.json) include failures. First audio is the time from the end of the synthetic input to the first non-silent PCM packet at the client.

| Attempt | Connected | Strict passes | First audio median / p95 | What happened |
| --- | ---: | ---: | ---: | --- |
| Before, first call | 253 s | 11/12 | 2.09 / 6.71 s | Controller interrupted a stalled comparison and the probe ended. |
| Before, second call | 619 s | 29/30 | 2.26 / 4.41 s | One partial answer, then a provider reconnect. The median includes its first packet. |
| After | 620 s | 28/30 | 2.25 / 5.04 s | Audio on all 30 turns. One ready event, no reconnects or text fallbacks. Two USD clarification checks failed. |

On the final run all 27 evidence-bearing turns passed the content checks. Of those, 24 cards arrived within three seconds. Interruptions flushed in 47, 42 and 44 ms. No turn met the 1.2-second target. The transcript heuristic rejected two of the three rupee clarifications. Neither produced a financial card or action. The endurance log omits transcripts, so it cannot distinguish a wording mismatch from a model error. Three separate follow-up probes explicitly asked for USD, including one after the payoff, shorter-term and fee questions. They do not change the original result.

## Cloud Run and live browser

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
