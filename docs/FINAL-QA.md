# Meridian release checks · December 16, 2026

## December 16 · Live provider verification · 0b97d83

[Release evidence](voice-live-ci-2026-12-16.json) · [Preview QA](https://github.com/404kidwiz/meridian-financial-fde/actions/runs/49907322438) · [Live CI](https://github.com/404kidwiz/meridian-financial-fde/actions/runs/49908668719) · [Reproduce](RELEASE.md) · [Independent review](ANTIGRAVITY-AUDIT.md)

QA verified 50/50 loan voice turns, 10/10 card lookups and 5/5 text requests on `meridian-demo-voice-b709d47e0b7e`. Regional loan first audio measured 831.5 ms at the median and 1,546 ms at p95. Card results were 850 and 960 ms respectively. Regional times stop at the first non-silent socket packet.

| Test | Result |
| --- | --- |
| [Loans](voice-cloud-run-live-ci-2026-12-16.jsonl) | 50 returned, 50 verified. 45 within 1,200 ms. Evidence maximum 960 ms. Interruption flush maximum 53 ms. |
| [Cards](cards-cloud-run-live-ci-2026-12-16.jsonl) | 10/10 verified. Evidence p95 546 ms. |
| [Text](planner-cloud-run-live-ci-2026-12-16.jsonl) | 5/5 verified. |
| GitHub-hosted macOS | Ten card turns and five text requests passed through the public preview. Slowest card first audio 1,938 ms. |
| Mac to preview | 10/10 loan turns, 921 ms median, 1,781 ms maximum. Three synchronized callers verified at 1,279 / 1,111 / 879 ms. |
| Chrome to preview | The $129 read took 974 ms in the four-card run and 1,024 / 1,109 / 1,008 ms when repeated, compared with 3,737 ms previously. One Harbor Market read took 2,049 ms. |

The Chrome clock measures scheduled clip end to first Web Audio buffer scheduling. The three loan turns took 1,065 / 1,062 / 961 ms. All twelve browser turns matched with zero scheduling gaps over 20 ms. The assistant listened to the loan playback recording and heard the full English greeting and three accurate answers. Physical speakers, microphones and human screen-reader acceptance remain open.

### Local gateway with real Gemini

- A real idle disconnect returned to ready in 340 ms. The next answer took 857 ms, compared with 1,567 ms in the previous sample. A separate $5,000 comparison survived an idle disconnect. The $2,000 follow-up took 774 ms and retained the correct strategy and savings. All eight questions on a separate 657-second call passed. No shutdown advisory occurred on that extended run.
- The [advisory test](../scripts/voice_advisory_smoke.py) injected a simulated warning into real speech. All 31 remaining provider packets matched the downstream bytes in order. A naturally occurring mid-speech advisory remains unobserved.
- A deliberate [encrypted connection cut](../scripts/voice_network_smoke.py) flushed audio in 7 ms and reconnected in 346 ms. The new comparison took 766 ms. A separate pre-playback disconnect recovered the original verified read in 1,192 ms.
- The [capacity test](../scripts/voice_capacity_smoke.py) verified all 16 turns across four persistent callers over 67.69 seconds. Median first audio was 883 ms, maximum 1,199 ms. A fifth caller received busy code 4429 without consuming another local provider attempt and succeeded in 814 ms after a slot opened. This was a local single-process test.

### Reproducibility and limits

The decoder sweep covered ten fixed clips, three input rates and 320 offsets per clip. It cached byte-identical inputs after silence normalization. The 9,600 matches measure alignment robustness on these clips, not general recognition accuracy. Strict amount and merchant guards remain in force.

All 620 backend tests including Chrome, 36 browser journeys and four local smoke checks passed. The release verifier checked both CI jobs, all 91 source files, the active image digest and 100% traffic. The live workflow window contained one voice connection and five successful chat requests on that revision. The preceding rollback and automated Orca evidence below apply to the prior release. The browser assets were unchanged. Physical and human acceptance are separate from these measurements.

---

## December 16 · Restored release c3cf324

[GitHub CI](https://github.com/404kidwiz/meridian-financial-fde/actions/runs/49896627180) · [Live checks](voice-recovery-2026-12-16.json) · [Independent audit](ANTIGRAVITY-AUDIT.md)

The public preview serves `meridian-demo-voice-ff00ba98ac43`. QA verified 50/50 loan voice turns, 10/10 card lookups and 5/5 text requests. Regional loan first audio measured 866 ms at the median and 1,463 ms at p95. Card results were 845 and 999 ms respectively. This measures first non-silent audio at the socket. Browser and physical playback add separate delays.

| Test | Result |
| --- | --- |
| [Regional loans](voice-cloud-run-restored-2026-12-16.jsonl) | 50 returned, 50 verified, 43 within 1,200 ms. Evidence maximum 1351 ms. Interrupt flush maximum 71 ms. |
| [Regional cards](cards-cloud-run-restored-2026-12-16.jsonl) | 10/10 verified, evidence p95 533 ms. |
| [Regional text](planner-cloud-run-restored-2026-12-16.jsonl) | 5/5 verified. |
| Mac to preview | 10/10 loan turns verified. Median 940.5 ms, maximum 1,495 ms. |
| Three synchronized questions | Before, 4,154 / 1,187 / 1,811 ms with two native fallbacks. After, 1,267 / 1,058 / 1,252 ms with three verified reads. Each sample covers one burst. |
| Headless Chrome, synthetic microphone | Four card matches at 1,084 / 1,202 / 992 / 3,737 ms. Three loan responses at 1,018 / 1,053 / 972 ms. Zero scheduling gaps over 20 ms. |

After the independent audit, a separate four-call burst reached the preview concurrency limit. All four sessions returned verified reads at 982, 1,247, 1,379 and 942 ms. This short sample does not measure sustained capacity.

### What remains uncertain

The 3,737 ms card reply is a real outlier. The service logged one native fallback during that browser sample. Aggregate logs cannot prove which request used it. The earlier built-in browser stall remains historical evidence. The Chrome playback recording contained the full English welcome, payment explanation and both comparisons. The assistant reviewed the audio before the speakers. No physical microphone, room echo or human screen-reader acceptance was measured.

### Failure recovery and timing

All provider fault exercises ran through a local gateway with real Gemini connections and synthetic questions. The public preview received no injected faults.

- A natural idle disconnect after 120 seconds logged an SDK API error. Reconnecting to ready took 480 ms. The next answer took 1,567 ms from the end of the question.
- During an eight-turn call lasting 657 seconds Gemini issued a genuine shutdown advisory between turns. The gateway rotated in 550 ms. The next answer took 2,165 ms. All eight turns passed. A separate continuous six-turn run passed with first audio at 743–899 ms. A live advisory during playback remains unverified.
- The [encrypted relay](../scripts/voice_network_smoke.py) deliberately cut a live response after non-silent audio. The gateway flushed in 12 ms and reconnected in 350 ms. No replay occurred in the one-second observation window. The next comparison was correct at 853 ms. A [pre-playback close](../scripts/voice_disconnect_smoke.py) recovered the original verified answer in 2,249 ms.
- Chrome speaker loopback passed with a 180 ms delay at half gain, zero non-silent outgoing echo packets and a valid caller control. Real Orca, controlled through AT-SPI in Chromium, passed nine checks on the release bundle. The incorrect-code announcement count fell from two to one. Focus returned to the first digit, the retry succeeded and the receipt was announced.

### Deployment and test evidence

All 91 packaged files matched the source commit. GitHub's original Docker Hub pulls failed with 401 and 429 responses. The workflow now pulls both unchanged pinned base digests through Google's public mirror. The release passed GitHub CI, 588 backend tests including Chrome, four local smoke checks and 36 Playwright journeys.

Cloud Run switched 100% of traffic from `ff00ba98ac43` to `f4c0f9e5a292`, checked live assets, sessions, scoped authorization and snapshots, then restored 100% to `ff00ba98ac43`. The restored image digest and original settings matched. The public walkthrough passed before and after rollback, including duplicate prevention, verification and the reopened receipt. A rollback can reset simulated sessions.

---

## December 16 · Voice follow-up · bd8cbbb

[Source](https://github.com/404kidwiz/meridian-financial-fde/commit/bd8cbbbc0f7caa881fa22fd9172b6cfaf8da7f89) · [CI](https://github.com/404kidwiz/meridian-financial-fde/actions/runs/49886503617) · [Release evidence](voice-advisory-2026-12-16.json) · [Independent audit](ANTIGRAVITY-AUDIT.md)

Cloud Run routed 100% of traffic to `meridian-demo-voice-f4c0f9e5a292`. The deployment check verified all 91 packaged files and the image digest. QA verified 50/50 loan voice turns, 10/10 card lookups and 5/5 text requests. Regional loan first audio measured 942.5 ms at the median and 1,482 ms at p95. Card results were 1,055 and 1,302 ms respectively. The clock stops at the first non-silent packet and excludes speaker playback.

| Sample | Result |
| --- | --- |
| [Loans](voice-cloud-run-advisory-2026-12-16.jsonl) · five calls, ten planned turns each | 50 verified, 50 returned. 39 within 1,200 ms. The p95 target is 2,000 ms. Evidence arrived within 957 ms on all 45 reads. All five interruptions flushed within 57 ms. |
| [Cards](cards-cloud-run-advisory-2026-12-16.jsonl) | 10 verified. Evidence p95 849 ms. |
| [OpenRouter](planner-cloud-run-advisory-2026-12-16.jsonl) | 5 verified |
| Mac to public preview | 10/10 verified. First audio in ms by turn — 1061, 1234, 960, 913, 1021, 1671, 1116, 1087, 1012, 1528. |
| Three simultaneous sessions | 3/3 verified. Two used native recognition. First audio in ms — 2746, 1276, 1977. |
| Headless Chrome, synthetic microphone | 4/4 matched. Clip end to Web Audio scheduling in ms — 1308, 1549, 1299, 1666. 0 scheduling gaps above 20 ms. |
| Controlled disconnect | Real Gemini stream closed deliberately at a local endpoint before playback. Recovery in 1941 ms with the original verified answer and generation. |
| Local regression | 586 backend tests including Chrome, 35 browser journeys and four smoke flows passed. |

### Why the voice path changed

The card recognizer now tolerates a repeated word fragment and inflected search verbs. Concurrent reads share a bounded wait for recognition. The controller validates lookup details from the caller's full request before honoring a model tool call. If the request remains ambiguous, it asks for clarification. The three-second card watchdog bounds waiting for verification. It cannot guarantee that speech will begin within three seconds.

The [first deployed fix](voice-first-run-2026-12-16.json) verified 36 of 50 planned loan turns. Two trials stopped and twelve turns went unrun. One interruption test stopped on reconnect before its trigger. A provider shutdown notice cut off the other call during playback. The controller now defers that notice while capturing speech, awaiting a transcript or playing a reply. A genuine disconnect still activates recovery. Independent QA reproduced the pending-transcript bug and verified the patch with 21 targeted checks.

The earlier built-in browser stalled for 18.05 seconds on Orchard Supply. The Chrome probe uses prerecorded synthetic questions. It measures scheduling and visible evidence. Room echo, physical speaker playback, a sustained multi-instance load and this revision's rollback remain unverified. Earlier rollback evidence applies only to the revisions tested then.

## Earlier release evidence

## December 16 · Delivery, voice and receipt verification

[Release record](cloud-run-qa-validation-2026-12-16.json) · [Source](https://github.com/404kidwiz/meridian-financial-fde/commit/bfbf3a8e84d42ad9195981e9094abd501f74811c) · [CI](https://github.com/404kidwiz/meridian-financial-fde/actions/runs/49869845193) · [Independent review](ANTIGRAVITY-AUDIT.md)

Cloud Run served `meridian-demo-voice-9be721b237ad` at 100%. All 91 files in the build archive matched commit `bfbf3a8`. Cloud Build in us-west1 ran the [original measurement clients](../scripts/voice_trials.py) against the public URL with synthetic Mac-generated audio clips. Only speech synthesis was replaced with the stored clips. Each call ran independently so a failed connection could not cancel later calls. The timings below apply to this short network path. A Mac on a wider network can have different results. The loan set used five sequential calls of ten turns. No turns were removed. The comparison thresholds for the smaller card sample are the same as for loans.

| Live check | Result | Reference |
| --- | --- | --- |
| [Loan voice](voice-cloud-run-validation-2026-12-16.jsonl) | 50/50 verified | 50/50 |
| Loan median and p95 | 975 and 1,576 ms | ≤1,200 and ≤2,000 ms |
| Loan evidence cards | 45/45 on time, 991 ms maximum | 45/45 within 3,000 ms |
| Interruption stops | 5/5 on time, 56 ms maximum | 5/5 within 300 ms |
| [Card voice](cards-cloud-run-validation-2026-12-16.jsonl) | 10/10 verified, 1,118 and 3,903 ms median and p95 | 10/10, same timing reference |
| [Live text](planner-cloud-run-validation-2026-12-16.jsonl) | 5/5 verified | Live, complete, grounded, no proposal |

First audio measures the interval from the end of synthetic speech to the first non-silent audio packet. Setup and playout are separate. 38 loan replies arrived within 1.2 seconds. The slowest took 1,712 ms. The first connection took 209 ms.

**How the call recovers.** If the provider disconnects before any answer audio, Meridian may start a fresh stream with just the verified read. This requires current evidence and a completed result. A cancellation, new speech, ticket, pending action or switch to text rules it out. It consumes the same reconnect budget as a silent read. A new regression test first reproduced the lost answer, then verified one readback of the same generation. A second test drops the provider after speech begins and proves that partial speech is never replayed. The provider error was injected locally. We did not force a live provider failure.

**Merchant lookup.** The card recognizer can take a second pass at a short, unclear merchant name. It now has up to 840 ms after the pause to finish, instead of 420 ms. It proceeds immediately on a complete result. Loans keep the 420 ms limit. For merchant-only requests, the Gemini instructions explicitly allow an empty amount. If the model skips a lookup, the server withholds the proposed audio. A settled, explicit read can trigger a fresh lookup. Otherwise the service asks for clarification in English. This path cannot dispute a transaction or submit a request.

**Card timing.** The slowest lookup, the $129 purchase by amount, returned evidence in 3,137 ms and first audio in 3,903 ms. Both exceeded the reference limits. The same transaction by name took 992 ms for evidence and 1,472 ms for audio. With only ten observations, the nearest-rank p95 is the slowest response. The built-in browser test overlapped this regional card test. Its results appear separately below.

**Microphone bursts.** In the regression test, a burst of 135 microphone frames filled the queue before the writer got a chance to drain it. A nearly full input queue now gives the writer up to 80 ms to drain before recovery. Under ordinary load there is no additional wait. Stopping a call, retiring a session or replacing the stream discards a waiting frame. The test reproduces one local failure mechanism. It does not establish what caused the earlier live interruptions.

Card dispatch previously took 298.15 ms at the median. The measured median was 47.70 ms on the Mac after the first change and 59.9 ms in this regional sample. The service starts the read-only dispute lookup while the customer speaks. It checks for writes after the other reads finish and requests fresh history if the version is uncertain. Policy, request status and writes still read fresh. Silent readback has a three-second deadline on both retry paths. Transcript fragments cannot extend it. Once speech starts, the regular playback watchdog takes over.

## Connection history

**Mac check on the deployed patch.** A separate ten-turn call from the Mac returned 10 replies and verified 10/10. Across 10 measured replies the median was 1,064 ms and the slowest took 1,714 ms. This small sample is separate from the five regional calls. The [release record](cloud-run-qa-validation-2026-12-16.json) includes the individual measurements under `mac_canary`.

**Before the card and disconnect fixes, release 9e6379b.** In the same region, [50/50 loan replies](voice-cloud-run-before-card-fix-2026-12-16.jsonl) verified at 1,060 ms median and 1,575 ms p95. The slowest reply took 6,365 ms. Evidence for one interrupted turn arrived in 5,706 ms, missing the three-second limit. The client verified [5/5 text requests](planner-cloud-run-before-card-fix-2026-12-16.jsonl) and [6/10 spoken card lookups](cards-cloud-run-before-card-fix-2026-12-16.jsonl). Four merchant questions produced speech without matching evidence. During that call, the server recorded four recognition timeouts. The trial retained no spoken transcript. It cannot establish whether these replies were clarifications or unsupported claims.

On the Mac, three concurrent calls verified. A separate ten-turn call stopped on the first question. Evidence arrived at 583 ms, then an upstream API error preceded an interruption before any speech. The system logged the exception class and no provider message. The underlying cause remains unknown. The [pre-fix report](voice-before-card-fix-2026-12-16.json) includes the incomplete call.

**Earlier Mac sample, release 33035bf.** Two initial attempts ended after two and six correct replies respectively. The first WebSocket closed shortly before the instance shut down. The second failed with a client exception group. The [five-call sample](voice-cloud-run-mac-2026-12-16.jsonl) that followed verified 32 of 50 planned turns. It recorded 35 replies. Two stopped during playback and one started without the expected evidence. One connection timed out. The final two calls completed. Every official loan gate failed on this sample because coverage was incomplete.

The same client verified [10/10 card lookups](cards-cloud-run-mac-2026-12-16.jsonl) and [5/5 text requests](planner-cloud-run-mac-2026-12-16.jsonl). Card first audio missed both targets at 1,360 ms median and 4,125 ms p95. The slowest lookup returned evidence in 854 ms. The gateway recorded 989 ms between sending the result and receiving speech. The remaining delay cannot be attributed to one source with these measurements. The [earlier report](voice-mac-report-2026-12-16.json) includes both aborted runs, the timing stages and three simultaneous calls. Of 18 supplemental health probes, one timed out and another took 6.49 seconds.

**Browser audio.** I tested the deployed preview in the built-in browser with a synthetic microphone and recorded the system audio. Both calls played a complete English greeting. I heard the $6.20 increase, $35 fee and $830.39 total, the $2,000 comparison with three months or $707.13, an English clarification after “qué” and the correct pending status at Harbor Market. No cutouts or switch to Spanish were audible in those recordings. The Orchard Supply question failed in this browser. The first 15 seconds of recording were silent. At 18.05 seconds Web Audio scheduled a reply. The displayed input stopped at “Find the Orchard” and two clarifications appeared. I could not verify that late reply by ear. The call ended normally, the microphone override was removed and the workspace returned to a fresh loan visit. The test overlapped the regional card check. No physical speaker or microphone was tested.

**Walkthrough and accessibility.** The development and Docker builds each passed four smoke checks and 35 Chrome journeys. All 539 backend and 118 frontend tests passed. Public Chrome covered six customers, seven card charges, microphone denial, mobile layouts and 13 axe scans. On the byte-identical frontend from the previous release, automated Orca navigation confirmed 11 controls. The approval flow focused the code entry and receipt. After verification the two final screen-reader runs announced completion without replaying the old proposal. One also announced the ticket separately. A local screen reader can echo typed digits. No physical microphone, room echo or human assistive-technology acceptance is claimed.

**Fallback for the failed lookup.** On the live preview, a separate Chrome run typed “Check the Harbor Market purchase” followed by “Find the Orchard Supply transaction.” The evidence showed the correct $72.50 pending authorization and $129 posted purchase. Choosing **Cards → Activity & requests → Review** beside Orchard Supply also worked. No flow proposed a dispute. The [frame alignment check](LIVE.md#frame-alignment-check) below the live results helps explain why the voice path varies. It cannot identify the source of the 18-second delay.

**Offline speech routing.** Across 144 synthetic utterances, 117 produced the expected decision, 27 deferred to Gemini and 0 selected a wrong local route. The set includes explicit refusals, similar merchant names and added noise at 15 dB signal-to-noise ratio. A deferral is not a verified Gemini answer.

**Capacity and recovery.** Three additional live calls ran together with distinct sessions and synchronized speech endpoints. 3/3 verified (explain 3,218 ms, compare 4,461 ms, latest 3,129 ms). All three exceeded the two-second audio reference and the three-second evidence limit. These three calls are separate from the 50 sequential turns. A separate local WebSocket test used a simulated provider to hold one of four calls, reject the fifth without consuming quota, then accept a replacement when capacity returned. The [Guided test](benchmark-validation-2026-12-16.json) completed 260 requests with zero errors. These samples do not establish capacity for 1,000 live conversations.

**Rollback.** Before the last three fixes, the public rehearsal moved from 6275884a725e to b40803671805 and back to 6275884a725e. The latest build subsequently passed checks at zero and full traffic. No additional rollback was attempted. During the rehearsal, both products passed health, asset, account-scope and operator-denial checks on all three legs. Revisions use temporary state. Start a new synthetic visit after a switch.

## Earlier evidence

[Customer preview](https://meridian-demo-k3trjsynja-uw.a.run.app/)

## December 16 · Startup, recovery and merchant recognition

Cloud Run served `meridian-demo-voice-b40803671805` at 100% throughout the sample. All 91 files in the Cloud Build archive matched [commit 4dce034](https://github.com/404kidwiz/meridian-financial-fde/commit/4dce03414152dce3fbc386becc0377732448cc5c). The candidate passed at zero traffic and the public endpoint repeated the checks after promotion. Image digest, assets, service settings and secret references were verified. The previous deployment and sample remain below for comparison.

### Loan voice

QA verified 50/50 loan voice turns. Median first audio was 1,090 ms and p95 was 1,910 ms. Both first-audio targets passed. The [capture](voice-cloud-run-recovery-2026-12-16.jsonl) covers five sequential calls with the same ten synthetic questions. Measurement starts at the end of speech and stops at the first non-silent PCM packet. It excludes connection setup, playback buffering and speaker latency.

| Measurement | Result | Limit | Outcome |
| --- | --- | --- | --- |
| Functional turns | 50/50 | 50/50 | Pass |
| Median first audio | 1,090 ms | ≤1,200 ms | Pass |
| P95 first audio | 1,910 ms | ≤2,000 ms | Pass |
| Slowest of 45 evidence cards | 1,132 ms | ≤3,000 ms | Pass |
| Slowest of 5 interruption stops | 188 ms | ≤300 ms | Pass |

The two middle measurements were 1,089 ms and 1,091 ms. P95 was observation 48. 29 replies arrived within 1.2 seconds and one exceeded two seconds. The slowest was 2,704 ms. The five connections took 524 ms, 650 ms, 684 ms, 699 ms, 467 ms in order.

The service now initializes its decoder at process startup. The first connection in the previous run took 5,209 ms. A network-isolated 1 CPU, 1 GiB local container needed 1,451 ms for application startup. This measures a different stage from the live socket setup. The 1.25-second recovery timer applies only to eligible verified reads before any response audio. The latest-payment lookup in call three recovered once. Evidence arrived in 466 ms. The watchdog fired 1,249 ms after dispatch and the first audio arrived 2,704 ms after speech ended. No other reply exceeded two seconds. Per-call medians in order were 1,053 ms, 1,252.5 ms, 1,154.5 ms, 1,065 ms, 1,018.5 ms.

### Card voice and free-form text

Separate samples verified 10/10 card lookups and 5/5 free-form text requests. Card first audio had a median of 1,437 ms and a p95 of 1,700 ms. The [card sample](cards-cloud-run-recovery-2026-12-16.jsonl) used one session with repeated lookups. A pass requires a single matching merchant, transaction, amount, currency, status and eligibility, backed by a source before the response audio. The ten-turn nearest-rank p95 is the maximum. Card measurements remain separate from the loan acceptance sample. The card median exceeded the loan reference by 237 ms.

| Scenario | Route | Evidence | First audio | Verified |
| --- | --- | --- | --- | --- |
| posted | verified read | 890 ms | 1,432 ms | Pass |
| pending | verified read | 1,003 ms | 1,442 ms | Pass |
| books | verified read | 1,203 ms | 1,700 ms | Pass |
| cafe | verified read | 715 ms | 1,172 ms | Pass |
| reversed | verified read | 839 ms | 1,325 ms | Pass |
| day 60 | verified read | 948 ms | 1,489 ms | Pass |
| day 61 | verified read | 778 ms | 1,413 ms | Pass |
| supply | verified read | 1,135 ms | 1,640 ms | Pass |
| cloud | verified read | 768 ms | 1,396 ms | Pass |
| studio | verified read | 1,055 ms | 1,617 ms | Pass |

The [planner sample](planner-cloud-run-recovery-2026-12-16.jsonl) checks sourced results, live mode, completion and absence of proposals. Total request time ranged from 1,111 ms to 2,363 ms. An integration test confirms that each prompt reaches the planner. [Recheck these files offline](../README.md#verification).

### Walkthrough and operational checks

- Hosted Chrome covered six profiles, seven transactions, merchant clarification, superseded approvals, duplicate disputes, mobile taps, microphone denial and text recovery. The loan walkthrough reopened the verified receipt after switching products. Principal stayed unchanged. The public app denied operator access.
- All 509 backend tests including Chrome, 118 frontend tests and the production build passed. Development and Docker each passed 32 browser journeys and four smoke flows. Local operator recovery, reset, 36 offline actions, 14 voice fixtures, four paused amounts and ten card replays passed.
- Automated checks found no reported violations across 13 public axe scans and confirmed 11 Orca announcements in Chromium. Among 96 offline speech cases, two clean and ten noisy recordings deferred to native recognition. Another 48 cases used two additional voices and new card prompts. Six clean and nine noisy cases deferred. Across all 144 cases no local tool selection was wrong. Native deferral does not establish what Gemini would answer. The initial synthetic regression set informed the alternate decoding speed. The two additional voices were held out. Human speech, device listening and manual assistive-technology testing remain open.
- The [Guided benchmark](benchmark-recovery-2026-12-16.json) completed 260 requests with zero errors. It excludes provider inference. [Rollback rehearsal](DEPLOY_GCP.md) used isolated local containers. The live service did not roll back.

## Earlier December 16 retest · be21421

Cloud Run served `meridian-demo-voice-a9bed4452672` at 100% throughout the sample. All 91 files in the Cloud Build archive matched [commit be21421](https://github.com/404kidwiz/meridian-financial-fde/commit/be21421351a1b7f0380d145c9b0f35e7b636092c). The candidate passed at zero traffic and the public endpoint repeated the checks after promotion. Image digest, assets, service settings and secret references were verified. The previous deployment and sample remain below for comparison.

### Loan voice

QA verified 50/50 loan voice turns. Median first audio was 1,224.5 ms and p95 was 2,287 ms. Both first-audio targets were missed. The [capture](voice-cloud-run-retest-2026-12-16.jsonl) covers five sequential calls with the same ten synthetic questions. Measurement starts at the end of speech and stops at the first non-silent PCM packet. It excludes connection setup, playback buffering and speaker latency.

| Measurement | Result | Limit | Outcome |
| --- | --- | --- | --- |
| Functional turns | 50/50 | 50/50 | Pass |
| Median first audio | 1,224.5 ms | ≤1,200 ms | Miss |
| P95 first audio | 2,287 ms | ≤2,000 ms | Miss |
| Slowest of 45 evidence cards | 1,866 ms | ≤3,000 ms | Pass |
| Slowest of 5 interruption stops | 244 ms | ≤300 ms | Pass |

The two middle measurements were 1,219 ms and 1,230 ms. P95 was observation 48. 22 replies arrived within 1.2 seconds and 3 exceeded two seconds. The slowest was 3,560 ms. The five connections took 5,209 ms, 518 ms, 622 ms, 549 ms, 525 ms in order.

The independent QA agent matched the three captures byte for byte and confirmed both misses. The offline loan report exits unsuccessfully even though each functional check passed. Cloud Run reported no server errors or recognition timeouts during the sample.

All three replies above two seconds came in call one. Comparison took 2,287 ms, the replacement after interruption took 3,549 ms and the recovered payoff took 3,560 ms. The payoff evidence arrived after 547 ms. Audio followed about 2,951 ms after the tool result, including a two-second recovery wait. The five call medians were 1,557, 1,097.5, 1,278, 1,080.5 and 1,284.5 ms.

Across the two December 16 runs, median loan dispatch fell from 46.04 to 40.17 ms while the median time from tool result to audio rose from 595.89 to 655.93 ms. These intervals point to speech generation and recovery for investigation. The samples do not establish a cause. No calls were excluded or repeated for scoring.

### Card voice and free-form text

Separate samples verified 10/10 card lookups and 5/5 free-form text requests. Card first audio had a median of 1,465.5 ms and a p95 of 1,643 ms. The [card sample](cards-cloud-run-retest-2026-12-16.jsonl) used one session with repeated lookups. A pass requires a single matching merchant, transaction, amount, currency, status and eligibility, backed by a source before the response audio. The ten-turn nearest-rank p95 is the maximum. Card measurements remain separate from the loan acceptance sample.

| Scenario | Route | Evidence | First audio | Verified |
| --- | --- | --- | --- | --- |
| posted | verified read | 1,008 ms | 1,421 ms | Pass |
| pending | verified read | 861 ms | 1,589 ms | Pass |
| books | verified read | 1,168 ms | 1,643 ms | Pass |
| cafe | verified read | 786 ms | 1,312 ms | Pass |
| reversed | verified read | 799 ms | 1,297 ms | Pass |
| day 60 | verified read | 987 ms | 1,510 ms | Pass |
| day 61 | verified read | 787 ms | 1,349 ms | Pass |
| supply | verified read | 1,105 ms | 1,608 ms | Pass |
| cloud | verified read | 762 ms | 1,258 ms | Pass |
| studio | verified read | 1,019 ms | 1,541 ms | Pass |

The [planner sample](planner-cloud-run-retest-2026-12-16.jsonl) checks sourced results, live mode, completion and absence of proposals. Total request time ranged from 1,394 ms to 2,216 ms. An integration test confirms that each prompt reaches the planner. [Recheck these files offline](../README.md#verification).

### Walkthrough and operational checks

- Hosted Chrome covered six profiles, seven transactions, merchant clarification, superseded approvals, duplicate disputes, mobile taps, microphone denial and text recovery. The loan walkthrough reopened the verified receipt after switching products. Principal stayed unchanged. The public app denied operator access.
- All 493 backend tests including Chrome, 118 frontend tests and the production build passed. Development and Docker each passed 32 browser journeys and four smoke flows. Local operator recovery, reset, 36 offline actions, 14 voice fixtures, four paused amounts and ten card replays passed.
- Automated checks found no reported violations across 13 public axe scans and confirmed 11 Orca announcements in Chromium. Among 96 offline speech cases, two clean and 11 noisy recordings deferred to native recognition. No local tool selection was wrong. The alternate speed was tuned with the same synthetic prompts. Human speech, device listening and manual assistive-technology testing remain open.
- The [Guided benchmark](benchmark-retest-2026-12-16.json) completed 260 requests with zero errors. It excludes provider inference. [Rollback rehearsal](DEPLOY_GCP.md) used isolated local containers. The live service did not roll back.

## December 16 · Earlier measured release and local corrections

[Customer preview](https://meridian-demo-k3trjsynja-uw.a.run.app/) · [Evidence](cloud-run-qa-2026-12-16.json) · [Antigravity review](ANTIGRAVITY-AUDIT.md) · [Before a bank pilot](PRODUCTION-READINESS.md)

Cloud Run sent all traffic to `meridian-demo-voice-5f647786c7b8` before and after the sample. [Source 988ee6c](https://github.com/404kidwiz/meridian-financial-fde/commit/988ee6c4aebc4052010cf69f9065a92b77701998) passed [GitHub Actions](https://github.com/404kidwiz/meridian-financial-fde/actions/runs/49802435333). All 91 Cloud Build files matched the tested source by SHA-256. The candidate started at zero traffic. Its image digest, configuration, account scopes, health checks and three packaged assets matched before promotion. The public site passed those checks again.

### Loan voice acceptance

QA verified 50/50 synthetic loan voice turns. Median first audio was 1,211.5 ms and p95 was 1,953 ms. The loan sample missed at least one first-audio target. The [capture](voice-cloud-run-2026-12-16.jsonl) contains five sequential calls, each with the same ten synthetic turns on Marcus’s loan. The clock runs from the end of speech to the first non-silent packet. Connection setup, browser buffering and sound at the listener’s ear fall outside this measurement.

| Check | Measured | Goal | Result |
| --- | --- | --- | --- |
| Verified turns | 50/50 | 50/50 | Pass |
| Median first audio | 1,211.5 ms | ≤1,200 ms | Miss |
| p95 first audio | 1,953 ms | ≤2,000 ms | Pass |
| Slowest of 45 evidence cards | 1,294 ms | ≤3,000 ms | Pass |
| Slowest of 5 interruption signals | 203 ms | ≤300 ms | Pass |

24 replies arrived within 1,200 ms. 2 exceeded two seconds. The slowest took 2,090 ms. Connection setup took 5,815 ms, 657 ms, 515 ms, 523 ms, 489 ms in call order. We checked ranks 25 and 26 for the median and rank 48 for p95. No turns were removed or repeated to improve the result.

### Separate card and planner checks

Separate checks verified 6/10 card voice lookups and 5/5 free-form text requests. Card first audio had a median of 1,800 ms and a p95 of 3,952 ms. For ten turns, nearest-rank p95 is the slowest response. The [card sample](cards-cloud-run-2026-12-16.jsonl) covers seven transactions, including duplicate amounts, pending and reversed purchases, and the 60-day boundary. Each lookup checks the record, merchant, amount, currency, status, eligibility and evidence source. Approvals remain on screen. The [text sample](planner-cloud-run-2026-12-16.jsonl) checks structured results, completion, live mode and absence of proposals. An offline integration test confirms all five prompts reach the planner. The [verification commands](../README.md#verification) run without paid access.

### Walkthrough and regression coverage

- Hosted Chrome covered all six profiles, seven card transactions, duplicate amounts, a new merchant selection, stale drafts, repeat disputes, microphone denial, switching to text and mobile navigation. The loan walkthrough changed an estimate, verified one synthetic request and reopened its receipt after a product switch. Principal stayed unchanged. Operator access was denied.
- All 477 backend tests including Chrome and 118 frontend tests passed. Both local development and Docker passed 32 browser journeys and four smoke flows each. Local checks covered operator recovery and reset, 36 offline tour actions, 14 speech fixtures and four decoder pause cases. The [load run](benchmark-2026-12-16.json) completed 260 requests without errors.
- The 13 public axe scans reported no violations. Automated Chromium and Orca checks recorded 11 focus announcements. Core Audio rendered frames through a muted app mixer on a Mac. These checks leave human listening, a physical microphone and full assistive-technology journeys open.
- All six local synthetic payment reads matched the expected profile. Three synthesized voices each exercised ten local routing cases in quiet and again with 15 dB signal-to-noise ratio. One quiet case and six noisy cases deferred to native recognition. None selected a wrong local tool. These checks stop at routing.
- A simulated reconnect burst allowed eight attempts from one visit. Four equally interleaved visits got five each under the shared cap of 20. Clearing the anonymous cookie can reset a visit’s allowance. The shared per-process cap still applies. See [deployment and rollback](DEPLOY_GCP.md).

An earlier local Chrome capture timed out under competing browser loads. It passed in isolation and in the complete rerun. The first CI image probe received a reset during startup. The workflow now retries startup errors for a bounded period. The full workflow passed on the deployed source.

### Local follow-up before redeployment

The [local test record](local-voice-2026-12-16.json) covers the changes after the 65 paid checks. All 493 backend tests including Chrome, 118 frontend tests and the production build passed. The development and Docker builds each passed 32 browser journeys and four read-only smoke checks. All 14 speech fixtures and four mid-amount pause cases passed.

The [offline card replay](../scripts/replay_card_reads.py) matched all ten expected records without a proposal. Run `cd backend && uv run --frozen python ../scripts/replay_card_reads.py` on a Mac with the English model, say and ffmpeg installed. This uses a temporary ledger. It exercises the detector, local recognition and real account tools. It does not play a Gemini reply. The alternate decoder speed was tuned with the same synthetic prompts, so this is regression evidence only.

In a frame comparison with the decoder ready, nine of ten standalone loan prompts reached the read decision three 20 ms frames earlier. The interrupted question was played in isolation. This does not measure a live interruption or predict end-to-end latency. With three synthesized voices and 16 routing cases each, two of 48 quiet and 11 of 48 noisy recordings deferred to native recognition. No case selected an incorrect local tool. The fallback itself was not tested against Gemini again.

## December 15 · Previous measured release

**[Customer preview](https://meridian-demo-k3trjsynja-uw.a.run.app/)** · [Production readiness](PRODUCTION-READINESS.md) · [Release evidence](cloud-run-neon-qa-2026-12-15.json) · [Raw synthetic trials](voice-cloud-run-neon-2026-12-15.jsonl)

### Post-audit customer preview

Cloud Run served `meridian-demo-voice-d306ecb248f1` at 100% traffic from [source a94ee8c](https://github.com/404kidwiz/meridian-financial-fde/commit/a94ee8ce0803d693f3fe7123e4e709668fbcbab5). QA verified 50/50 synthetic voice turns. Median first audio was 1,122.5 ms and p95 was 1,636 ms. All five checks passed, including both first-audio targets.

| Check | Observed | Release target | Result |
| --- | ---: | --- | --- |
| Verified voice turns | 50/50 | 50/50 | Pass |
| Median first audio | 1,122.5 ms | ≤1,200 ms | Pass |
| p95 first audio | 1,636 ms | ≤2,000 ms | Pass |
| Slowest evidence card | 1,074 ms | ≤3,000 ms across 45 cards | Pass |
| Slowest interruption signal | 213 ms | ≤300 ms across five interruptions | Pass |

**Measurement.** Five calls each used the same ten synthetic questions on Marcus’s loan. All turns count. Median uses positions 25 and 26, and p95 uses position 48. The clock starts at the end of speech and stops at the first non-silent response packet. Of the 50 replies, 31 arrived within 1,200 ms and 0 exceeded 2,000 ms. The slowest took 1,728 ms. Browser buffering, device sound, accents and human listening remain outside this sample.

**Which turns took longer?** The 45 verified reads had a 1,105 ms median and 1,497 ms p95. The five interruption replies used the native route and took 1,594 to 1,728 ms, with a 1,636 ms median. This measures when the replacement answer starts. The separate 213 ms maximum measures the signal to clear the previous audio. The latency targets apply to the full sample. The first connection took 6.12 seconds and the next four took 0.52 to 0.75 seconds.

**Audit and walkthrough.** Chrome verified that “Something else” retired a $489 draft. A follow-up could not submit it. A $27.50 request needed a merchant choice, Northline Cafe produced one ticket, a repeat found the existing dispute and a fresh visit showed no ticket. Google Antigravity reviewed source and saved evidence separately. See [the audit and remaining improvements](ANTIGRAVITY-AUDIT.md).

**Deployment.** A first deployment (`meridian-demo-voice-8aec54937d04`) revealed a skipped heading level in the account panel. We fixed that before the new voice sample and repeated the browser checks. The final archive matched all 91 source files. Health, the home page, packaged JavaScript and CSS, both account snapshots and operator denial passed at zero traffic and again at full traffic. The checked revision and image digest were unchanged after QA. Hosted Chrome checks covered six profiles, seven transactions, history filtering, the privacy disclosure, denied microphone access, text fallback and mobile product switches.

**Local checks.** All 442 backend tests including Chrome, 110 frontend tests, 32 browser tests per build and four smoke flows per build passed. Developer and packaged runs used synthetic data. The 14 speech fixtures and four decoder pause checks passed. The nine-screen offline tour passed all 36 navigation checks. The production build reported a 521.13 kB minified JavaScript bundle, 216.79 kB compressed.

**Limits.** This release is for bounded synthetic review. The public preview caps simultaneous calls at four and Gemini connection attempts at 20 per hour per process. See [the deployment notes](DEPLOY_GCP.md) and [the pilot requirements](PRODUCTION-READINESS.md).

## December 15 · Previous measured release `meridian-demo-voice-6b42e6ff6889`

[Archived evidence](cloud-run-review-qa-2026-12-15.json) · [50 prior turns](voice-cloud-run-review-2026-12-15.jsonl)

Cloud Run previously served `meridian-demo-voice-6b42e6ff6889` at 100% traffic from [source e773477](https://github.com/404kidwiz/meridian-financial-fde/commit/e773477ab94783988a11ba9b08cdcc014018671d). QA verified 50/50 synthetic voice turns. Median first audio was 1,090.5 ms and p95 was 1,650 ms. All five checks passed, including both first-audio targets.

| Check | Observed | Release target | Result |
| --- | ---: | --- | --- |
| Verified voice turns | 50/50 | 50/50 | Pass |
| Median first audio | 1,090.5 ms | ≤1,200 ms | Pass |
| p95 first audio | 1,650 ms | ≤2,000 ms | Pass |
| Slowest evidence card | 2,585 ms | ≤3,000 ms across 45 cards | Pass |
| Slowest interruption signal | 159 ms | ≤300 ms across five interruptions | Pass |

**Measurement.** Five calls each used the same ten synthetic questions on Marcus’s loan. All turns count. Median uses positions 25 and 26, and p95 uses position 48. The clock starts at the end of speech and stops at the first non-silent response packet. Of the 50 replies, 34 arrived within 1,200 ms and one exceeded 2,000 ms. That $5,000 comparison took 3,157 ms on the native audio path. The service logged one recognition timeout. No turns were discarded. First connection setup took 7,179 ms. Browser buffering, device sound, accents and human listening remain outside this sample.

**Independent walkthrough.** The QA agent independently graded the 50-turn capture and recommended a limited synthetic review. On the public app, QA checked the disclosure, compared $5,000 with $2,000, confirmed a synthetic request, reopened its receipt and verified that a fresh visit showed no requests. QA switched through all six profiles, checked the 390 × 844 phone layout and verified fallback to text after microphone denial. Pending, reversed and expired charges offered no dispute. The selected Northline Cafe purchase offered a dispute. A follow-up test looked for the amount in a loan-only element after the card action had appeared. The amount and merchant were verified in the local browser suite. The hosted walkthrough used eight text turns. QA also independently passed all 15 local journey tests and the microphone denial test.

**Deployment.** The uploaded archive matched all 91 source files. Health, the home page, packaged JavaScript and CSS, both account snapshots and operator denial passed at zero traffic and again at full traffic. The checked revision and image digest were unchanged after QA. Hosted Chrome checks covered six profiles, seven transactions, history filtering, the privacy disclosure, denied microphone access, text fallback and mobile product switches.

**Local checks.** All 415 backend tests including Chrome, 110 frontend tests, 28 browser tests per build and four smoke flows per build passed. Developer and packaged runs used synthetic data. The 14 speech fixtures and four decoder pause checks passed. The nine-screen offline tour passed all 36 navigation checks. The production build reported a 520.06 kB minified JavaScript bundle, 216.45 kB compressed.

**Limits.** This release is for bounded synthetic review. The public preview caps simultaneous calls at four and Gemini connection attempts at 20 per hour per process. See [the deployment notes](DEPLOY_GCP.md) and [the pilot requirements](PRODUCTION-READINESS.md).

## December 15 · Previous public release `meridian-demo-voice-38ac39ac5e38`

[Deployment and QA evidence](cloud-run-refresh-qa-2026-12-15.json) · [Previous 50 trials](voice-cloud-run-refresh-2026-12-15.jsonl) · [Reproduction instructions](DEPLOY_GCP.md#checking-the-public-release)

Each column below contains a separate five-call public test. All three used the same ten questions per call. The scores include every turn.

| Measure | [First public run](voice-cloud-run-2026-12-15.jsonl) | [Earlier recognition](voice-cloud-run-timing-2026-12-15.jsonl) | Previous release | Target | Previous result |
| --- | ---: | ---: | ---: | ---: | --- |
| Verified turns with speech | 50/50 | 50/50 | 50/50 | 50/50 | Pass |
| Median first audio | 1,637 ms | 1,326 ms | 1,088 ms | ≤1,200 ms | Pass |
| p95 first audio | 4,383 ms | 2,392 ms | 1,613 ms | ≤2,000 ms | Pass |
| Slowest evidence card | 2,942 ms | 1,645 ms | 1,140 ms | ≤3,000 ms | Pass |
| Slowest interruption signal | 184 ms | 209 ms | 165 ms | ≤300 ms | Pass |
| Server-recognized turns | 22 | 40 | 45 | — | — |

**Timing.** 37 of 50 replies arrived within 1,200 ms. No reply took longer than two seconds. The slowest took 1,669 ms. No reconnects occurred in this run. The first connection took 5,554 ms to set up. The remaining four took 476 ms to 536 ms.

**Opening question.** When a caller speaks immediately, the decoder fills the missing lead-in with silence. The [parser](../backend/app/domains/guided.py) can also recognize a past increase question without an introductory “why.” Native fallback receives only the original frames. Server recognition handled 5/5 opening questions, previously 0/5. Median first audio for this question changed from 2,392 ms to 1,116 ms. The sample measures the two changes together.

**Long comparisons.** If an immutable lookup would be older than 2.5 seconds by the end of the pause, the [voice gateway](../backend/app/platform_core/voice_reads.py) starts its replacement while recognizing speech. Account, session and generation checks still apply. Policies and actions always use fresh data. Median first audio changed from 1,495 ms to 1,171 ms on the initial comparison and from 1,499 ms to 1,046 ms on the shorter-term question. Provider and network conditions can vary between runs.

**Independent QA.** The QA agent ran the public test in 10 minutes 39 seconds and independently graded the original capture. The saved file matches it byte for byte. All 15 projection turns passed amount or follow-up, strategy and savings checks. All five currency questions requested US dollars. No grounding warnings occurred. Cloud Run logged five interruptions, no recognition timeouts and no server errors during the check. The run used real Gemini speech and synthetic input over the public WebSocket. Each interruption replaced a payment-history reply as audio started.

**Clock and limits.** The client timed the end of input to the first non-silent response packet. The median uses positions 25 and 26 and p95 uses position 48 after sorting all 50 measurements. Setup, browser buffering and device playback are outside that clock. The checks validate structured results and audio activity. They cannot certify every spoken word, human accents, physical microphone performance or simultaneous calls.

**Release verification.** Cloud Build’s 91 files matched the tested snapshot. The new image passed health, frontend asset, account and operator-denial checks at zero traffic and again at the public URL. The same revision served all traffic before and after the sample. The service retained one CPU, 1 GiB of memory, preview limits, runtime identity and secret configuration. The previous revision `meridian-demo-voice-30938d24ce29` was ready for rollback at promotion.

**Local checks.** The backend passed 405 tests including Chrome and the frontend passed 110 tests. All 23 browser tests passed on both development and packaged builds. Both builds passed four smoke flows. All 14 speech-boundary fixtures passed. With the real recognizer, each of four pauses from 320 to 400 ms inside an amount yielded one correct calculation after the caller finished. On the one-CPU emulated AMD64 container all ten standalone fixtures selected the expected read. No paid provider was used for the offline replays.

## December 15 · Earlier recognition on Cloud Run

[Deployment and QA evidence](cloud-run-timing-qa-2026-12-15.json) · [All 50 trials](voice-cloud-run-timing-2026-12-15.jsonl)

On revision `meridian-demo-voice-30938d24ce29` the gateway began recognition after 40 ms of quiet and allowed up to 420 ms after the full 320 ms speech boundary. It added silence to the decoder’s copy of the input. Native fallback kept the original audio. The one-CPU, 1 GiB configuration stayed the same.

The QA agent completed and independently graded all 50 questions in 10 minutes 39 seconds. The median fell from 1,637 to 1,326 ms and p95 from 4,383 to 2,392 ms. Both missed their targets. Server recognition handled 40 turns, up from 22. All five interruptions and five opening questions used native Gemini. Four opening replies took longer than two seconds. The maximum card delay was 1,645 ms and the longest interruption signal took 209 ms. All expected values, generation checks and currency clarifications passed. No reconnects or grounding warnings occurred.

The first connection took 6,212 ms and the median setup took 530 ms. The service logged no recognition timeouts. The records cannot pin down the exact reason for each native fallback. The backend passed 392 tests, the frontend passed 110, and both browser suites passed all 23 tests.

## December 15 · First Cloud Run sample

[Deployment and QA evidence](cloud-run-qa-2026-12-15.json) · [All 50 hosted trials](voice-cloud-run-2026-12-15.jsonl) · [Reproduction instructions](DEPLOY_GCP.md#checking-the-public-release)

| Measure | Local gateway | Cloud Run | Target | Hosted result |
| --- | ---: | ---: | ---: | --- |
| Verified turns with non-silent speech | 50/50 | 50/50 | 50/50 | Pass |
| Median first audio | 1,015 ms | 1,637 ms | ≤1,200 ms | Miss |
| p95 first audio | 1,311 ms | 4,383 ms | ≤2,000 ms | Miss |
| Slowest of 45 evidence cards | 750 ms | 2,942 ms | ≤3,000 ms | Pass |
| Slowest of five interruption signals | 49 ms | 184 ms | ≤300 ms | Pass |

**Sample.** Five consecutive calls used the public HTTPS and WebSocket endpoints with ten synthetic questions per call. The clock ran from the end of input to the first non-silent PCM at the client. Connection setup, browser buffering and physical playback are separate. The hosted test interrupted the first audio of a real payment-history answer. The local test interrupted a deliberately delayed lookup. Public fault injection stayed disabled. The p95 is observation 48 of 50, with no outliers discarded.

**Timing.** 19/50 replies arrived within 1,200 ms and 24 took longer than two seconds. The slowest took 5,778 ms. The clock kept running through both reconnects. The first call took 4,916 ms to connect. The remaining four took 522 ms to 669 ms.

**Independent verification.** The QA agent matched the saved file to the original capture byte for byte and recomputed both latency statistics from all 50 turns in order. All 45 cards, five interruptions and five currency clarifications passed. No grounding warnings appeared. The two recovered comparisons took 5,512 ms and 5,778 ms. The checks establish that the expected data arrived with non-silent audio. They do not verify every spoken word. The [deployment record](cloud-run-qa-2026-12-15.json) ties this run to the public revision. The individual trial rows do not contain a revision ID.

| Hosted input route | Replies | Median first audio | p95 | Over two seconds |
| --- | ---: | ---: | ---: | ---: |
| Server recognition and Gemini speech | 22 | 1,098 ms | 1,236 ms | 0 |
| Native Gemini input | 28 | 3,382 ms | 5,512 ms | 24 |

**Investigation.** On this revision the server started recognition 160 ms before the normal endpoint and allowed another 80 ms. On one emulated AMD64 CPU with 1 GiB of memory, the recognizer identified all ten standalone questions correctly. Eight results arrived too late to use, including a 449 ms comparison. This reproduces a reason longer questions can fall back. The hosted records identify the selected route but cannot show exactly why each native turn took that path. Speaking over a reply also uses native Gemini input.

**Smoke checks.** The QA agent verified servicing-only permissions, loan and card snapshots, account switching and isolation, currency correction, text responses and WebSocket access controls. A generic card question correctly asked which charge to review. Selecting the $489 charge first let the subsequent question return that exact card. Browser checks covered the guided $2,000 comparison, both savings figures, the charge and a second borrower’s early-payoff terms. No tickets or approvals were created. The check used synthetic inputs and did not test a physical microphone or listening quality.

**Release.** All 91 files in the source archive used by Cloud Build matched the tested snapshot byte for byte. The new image passed health, asset, account and permission checks before receiving public traffic. Both hosted bundles matched the tested local output. This revision replaced `meridian-demo-r0c4be41`. The release retained the original runtime identity, secrets, public limits, one CPU and 1 GiB of memory. The backend suite passed 389 tests after adding public driver coverage.

## December 15 · Local gateway retest

[Five consecutive calls](voice-gemini-latency.jsonl) ran the same ten synthetic hands-free loan questions on one candidate. Each call included a replacement question during a slow lookup. The client timed the last input frame to the first non-silent answer packet. The clock includes speech detection and recognition. No trials, outliers or setup failures were dropped. The p95 is the 48th of 50 sorted observations.

| Check | Earlier run | New run | Target |
| --- | ---: | ---: | ---: |
| Verified turns with speech | 50/50 | 50/50 | 50/50 |
| Median first audio | 1,624 ms | 1,015 ms | ≤1,200 ms |
| p95 first audio | 2,380 ms | 1,311 ms | ≤2,000 ms |
| Slowest of 45 evidence cards | 1,297 ms | 750 ms | ≤3,000 ms |
| Slowest of 5 interruption signals | 45 ms | 49 ms | ≤300 ms |

**What changed.** Previously the gateway waited a median of 545 ms for Gemini to select a tool after the end of speech. The server can now recognize a short loan question during the existing silence window, choose an allowed read and run the same verified calculation. Gemini Live generates fresh speech on the open connection. All 50 questions used this [verified read path](ARCHITECTURE.md). No turn needed a reconnect. Of the 50 replies, 42 arrived within 1,200 ms. The longest took 1,330 ms.

**Connection and playback.** The first connection took 1,201 ms to set up. The next four took 327–363 ms. Of 45 turns with packet gap measurements, one reported a 21.13 ms upstream gap. That measure alone cannot establish whether a listener heard a break.

**Scope.** These measurements cover a synthetic English voice and sequential calls through the local gateway. They exclude call setup, browser buffering, physical speakers, microphone echo and the Cloud Run network. They do not establish performance for human accents, native Gemini microphone input or overlapping calls. On unclear or unsupported input, the gateway can send buffered audio to Gemini, adding delay. Check the amount on screen before approval. The tests verify card values, audio activity and grounding warnings. They cannot certify every spoken word.

**Independent QA passed.** The QA agent compared the saved file with the original run, recomputed the two percentiles and verified all 50 turns in order. It found no missing turns, early audio or grounding warnings. The file records pass/fail checks for the projected amounts and savings, without storing the raw card payloads. The agent also passed 194 focused tests in isolation, checked the ten standard utterances with the installed recognizer and confirmed byte-for-byte microphone fallback on action, negation and incomplete-amount examples. An interrupted lookup produced one replacement card and no stale speech request. This coverage overlaps the full suite.

**Local checks.** All 386 backend tests including Chrome and 110 frontend tests passed. Both development and container builds passed all 23 browser tests. The 14 offline speech fixtures included pauses of 320–400 ms. Ruff, Prettier and the production build passed. Vite flagged a 514.53 kB JavaScript bundle. [Guided servicing](servicing-gemini-latency.json) passed 260/260 requests, four fault scenarios and three action checks. The previous [20/20 OpenRouter check](servicing-release-qa.json) was separate.

**Packaging.** The development API, ARM64 package and emulated AMD64 preview each passed four smoke flows. The preview denied operator access on five endpoints and the browser showed $404.40 saved on the $2,000 comparison. Both images ran unprivileged and included the verified model. In an isolated one-CPU, 1 GiB detector replay without a network, the server selected local reads for 9/10 ARM64 fixtures and 3/10 emulated AMD64 fixtures. The remaining inputs went to the native adapter. Emulation cannot predict the hosted CPU’s latency.

Recheck the saved measurements offline with `cd backend && uv run --frozen python ../scripts/voice_trials.py --report ../docs/voice-gemini-latency.jsonl`.

## December 15 · Earlier voice baseline

The [five synthetic Gemini calls](voice-release-qa.jsonl) used the local gateway. Calls 1–3 ran before the final fix for audio packets shorter than 1 ms. Calls 4–5 ran after it. The combined sample includes every turn. It cannot establish a 50-turn result for the final build alone.

| Check | All five calls | Final two calls | Target |
| --- | ---: | ---: | ---: |
| Verified answers with audio | 50/50 | 20/20 | Every turn |
| First non-silent packet, median | 1,624 ms | 1,633 ms | ≤1,200 ms |
| First non-silent packet, p95 | 2,380 ms | 2,222 ms | ≤2,000 ms |
| Slowest evidence card | 1,297 ms (45 cards) | 1,249 ms (18 cards) | ≤3,000 ms |
| Slowest interruption signal | 45 ms (5 interruptions) | 45 ms (2 interruptions) | ≤300 ms |

**Timing and recovery.** Zero of 50 turns reached the first-audio goal of 1,200 ms. Of the 50 answers, 48 arrived without a fresh connection. Two verified reads recovered before speech began, taking 4,058 and 4,583 ms. The driver now recognizes a single recovery only when the verified card, reconnect and resumed speech belong to the same generation. It keeps the original latency clock. The offline command `cd backend && uv run --frozen python ../scripts/voice_trials.py --report ../docs/voice-release-qa.jsonl` exits 1 because the median and nearest-rank p95 exceed the thresholds.

The clock starts when synthetic input ends and stops at the first non-silent packet. It excludes browser buffering, device output and room acoustics. The 48 turns with speech-boundary timing took a median of about 404 ms to send that boundary and 1,210 ms from there to the first audio. A shorter browser buffer cannot fix this delay. No upstream starvation was recorded in the 45 turns reporting that metric. These checks verify the returned evidence, generation and audio signal. They cannot confirm every spoken word or physical echo cancellation.

**Voice fixes.** The gateway ignores near-silence and isolated clicks before speech so they cannot disable stall recovery. It retains quiet frames once speech starts. The browser buffers delayed packets and keeps the mic closed during the 300 ms speaker guard after **Stop**, including late acknowledgements. A Chrome test replayed the 294, 86 and 435 ms packet gaps and measured the rendered Web Audio signal. The 1.342-second fixture played with no internal gap of 30 ms or longer. All ten offline speech fixtures and four mid-amount pauses of 320–400 ms produced one speech boundary each.

**Local and packaged checks.** All 346 backend tests (including Chrome), 110 frontend tests and 23 browser tests passed. The browser suite passed on both the development server and the packaged application. Ruff, Prettier, TypeScript and the production build passed. Vite flagged the 514.53 kB minified JavaScript bundle (214.96 kB compressed). The ARM64 and AMD64 containers ran without provider keys as the unprivileged service user. Each passed four smoke flows. The AMD64 preview denied operator scope and all five operator endpoints returned HTTP 403. The guided $2,000 comparison showed $404.40 in savings with no operator controls.

**Independent QA.** A separate reviewer accepted the credential-free build after reproducing the single-sample issue and checking the fix. The final isolated subset passed 164 tests. A 38-test subset passed three consecutive runs. The reviewer also verified 53 frontend tests and four delayed playback and Stop replays. These overlap the full suite counts.

**[Text and load checks](servicing-release-qa.json).** All 20 live OpenRouter requests returned the expected cards in Live mode. Median completion took 1,549.2 ms (range 1,013.0–2,808.4 ms). The separate Guided benchmark passed 260/260 turns, four fault scenarios and three action checks. At 50 concurrent sessions, p95 was 963.14 ms and p99 was 997.61 ms.

## December 15 · Playback under packet delays

The in-app browser recorded two audible breaks during a $2,000 comparison. The recording contained three digital gaps of 294, 86 and 435 ms. The transcript appeared complete. We could not identify the source of the original delays from that trace. A separate hosted call measured 5,708 ms between returning verified tool data and receiving speech.

**Controlled replay.** A local test gateway split a new live Gemini answer at the same audio offsets and delayed the packets. With synthetic microphone input in the in-app browser, the opening buffer took 982 ms to fill under these conditions. The browser scheduled the first chunk 2,597 ms after input ended. All 18 scheduled chunks joined continuously. The reply was audible in English. A separate check of the browser’s rendered output found no runs of digital silence over 30 ms inside the answer. Neither test measures room acoustics. A separate test delayed the original provider by 5.7 seconds after the tool result. The fresh connection delivered the verified $2,000 projection after 4.20 seconds from end of input. The next question on the same call worked. Both tests deliberately introduced delays.

**[Ten questions with live Gemini](voice-playback.jsonl).** All ten functional checks passed through the local server. First non-silent PCM reached the client at a median of 1,630.0 ms and nearest-rank p95 of 2,471 ms. The slowest of nine cards took 1,229 ms. The interruption signal took 43 ms. This measures packet arrival before browser buffering and hardware output. The sample is too small to establish a sustained latency improvement. The 1,200 ms goal remains open.

**Checks.** 329 backend tests, 108 frontend tests, 22 browser tests and four keyless smoke checks passed.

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
