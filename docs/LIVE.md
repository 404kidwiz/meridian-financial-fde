# Live provider acceptance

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

[Local fault, concurrency and release evidence](FINAL-QA.md)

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

[Recovery, accessibility and rollback details](FINAL-QA.md)

---

## December 16 · Voice follow-up · bd8cbbb

[Source](https://github.com/404kidwiz/meridian-financial-fde/commit/bd8cbbbc0f7caa881fa22fd9172b6cfaf8da7f89) · [CI](https://github.com/404kidwiz/meridian-financial-fde/actions/runs/49886503617) · [Release evidence](voice-advisory-2026-12-16.json) · [Independent audit](ANTIGRAVITY-AUDIT.md)

Cloud Run routed 100% of traffic to `meridian-demo-voice-f4c0f9e5a292`. The deployment check verified all 91 packaged files and the image digest. QA verified 50/50 loan voice turns, 10/10 card lookups and 5/5 text requests. Regional loan first audio measured 942.5 ms at the median and 1,482 ms at p95. Card results were 1,055 and 1,302 ms respectively. The clock stops at the first non-silent packet and excludes speaker playback.

## Earlier release evidence

## December 16 · Voice and receipt checks on `meridian-demo-voice-9be721b237ad`

In the same region as Cloud Run, QA verified 50/50 loan voice turns. Median first audio was 975 ms and p95 was 1,576 ms. Both loan latency targets passed. In the regional test, card first audio was 1,118 ms at the median and 3,903 ms at p95. Timing ends at the first non-silent packet and excludes device playback. [Final QA](FINAL-QA.md) · [50 loan turns](voice-cloud-run-validation-2026-12-16.jsonl) · [10 card turns](cards-cloud-run-validation-2026-12-16.jsonl)

I tested the deployed preview in the built-in browser with a synthetic microphone and recorded the system audio. Both calls played a complete English greeting. I heard the $6.20 increase, $35 fee and $830.39 total, the $2,000 comparison with three months or $707.13, an English clarification after “qué” and the correct pending status at Harbor Market. No cutouts or switch to Spanish were audible in those recordings. The Orchard Supply question failed in this browser. The first 15 seconds of recording were silent. At 18.05 seconds Web Audio scheduled a reply. The displayed input stopped at “Find the Orchard” and two clarifications appeared. I could not verify that late reply by ear. The call ended normally, the microphone override was removed and the workspace returned to a fresh loan visit. The test overlapped the regional card check. No physical speaker or microphone was tested.

### Frame alignment check

After the browser failure, a local test varied the start of each synthetic clip by 0 through 17.5 ms in 2.5 ms steps. The test passed 16 kHz mono PCM through the current voice detector and recognizer in 20 ms frames at playback speed, with silence before and after each question. A stand-in counted the utterances that would go to Gemini. No provider received audio. Each input produced one local read or one handoff. The last four prompts are additional phrasings, separate from the regional score.

| Synthetic question | Local read | Handoff |
| --- | --- | --- |
| Find the Orchard Supply transaction. | 3/8 | 5/8 |
| Check the Harbor Market purchase. | 5/8 | 3/8 |
| Show the Juniper Books charge. | 8/8 | 0/8 |
| Show the Pine Studio purchase. | 8/8 | 0/8 |
| Review the one hundred twenty nine dollar charge. | 0/8 | 8/8 |
| Show the Orchard Supply charge. | 8/8 | 0/8 |
| Review the Orchard Supply charge. | 8/8 | 0/8 |
| Review the Orchard Supply purchase. | 8/8 | 0/8 |
| Show the one hundred twenty nine dollar charge. | 0/8 | 8/8 |

For the first prompt, recognition errors in the merchant or the word “transaction” prevented a complete match in five positions. The shorter “Show the Orchard Supply charge” matched in all eight. This small test uses one synthesized voice. It cannot establish real-world accuracy or explain a network delay. In a walkthrough, use the text box or select the merchant under **Activity & requests** if the name is unclear. Check the evidence before taking any action.

## December 16 · Voice retest on `meridian-demo-voice-b40803671805`

QA verified 50/50 loan voice turns. Median first audio was 1,090 ms and p95 was 1,910 ms. Both first-audio targets passed. Separate samples verified 10/10 card lookups and 5/5 free-form text requests. Card first audio had a median of 1,437 ms and a p95 of 1,700 ms. The first connection took 0.52 seconds. [Earlier results](FINAL-QA.md) · [Loans](voice-cloud-run-recovery-2026-12-16.jsonl) · [Cards](cards-cloud-run-recovery-2026-12-16.jsonl) · [Free-form text](planner-cloud-run-recovery-2026-12-16.jsonl)

## December 16 · Voice retest on `meridian-demo-voice-a9bed4452672`

QA verified 50/50 loan voice turns. Median first audio was 1,224.5 ms and p95 was 2,287 ms. Both first-audio targets were missed. Separate samples verified 10/10 card lookups and 5/5 free-form text requests. Card first audio had a median of 1,465.5 ms and a p95 of 1,643 ms. The first connection took 5.21 seconds. [Earlier results](FINAL-QA.md) · [Loans](voice-cloud-run-retest-2026-12-16.jsonl) · [Cards](cards-cloud-run-retest-2026-12-16.jsonl) · [Free-form text](planner-cloud-run-retest-2026-12-16.jsonl)

## December 16 · Previous preview

QA verified 50/50 synthetic loan voice turns. Median first audio was 1,211.5 ms and p95 was 1,953 ms. The loan sample missed at least one first-audio target. Separate checks verified 6/10 card voice lookups and 5/5 free-form text requests. Card first audio had a median of 1,800 ms and a p95 of 3,952 ms. The first connection took 5.82 seconds. These measurements exclude device playback. [Earlier results](FINAL-QA.md) · [Loan sample](voice-cloud-run-2026-12-16.jsonl) · [Card sample](cards-cloud-run-2026-12-16.jsonl) · [Text sample](planner-cloud-run-2026-12-16.jsonl)

## December 15 · First Antigravity review

QA verified 50/50 synthetic voice turns. Median first audio was 1,122.5 ms and p95 was 1,636 ms. Both first-audio targets passed. [December 15 results](FINAL-QA.md) · [All 50 turns](voice-cloud-run-neon-2026-12-15.jsonl). The measurement excludes connection setup, browser buffering and device playback.

## Before the Antigravity audit

QA verified 50/50 synthetic voice turns. Median first audio was 1,090.5 ms and p95 was 1,650 ms. Both first-audio targets passed. [Earlier results](FINAL-QA.md) · [All 50 turns](voice-cloud-run-review-2026-12-15.jsonl). The measurement excludes connection setup, browser buffering and device playback.

## Previous Cloud Run release

The [previous Cloud Run test](FINAL-QA.md) verified 50/50 synthetic voice turns. Both first-audio targets passed. The median was 1,088 ms and p95 was 1,613 ms. All 45 evidence cards and five interruptions passed. The [previous sample](voice-cloud-run-refresh-2026-12-15.jsonl), [earlier timing run](voice-cloud-run-timing-2026-12-15.jsonl) and [first hosted sample](voice-cloud-run-2026-12-15.jsonl) each contain 50 turns. They measure the end of input to the first non-silent packet and exclude connection time, browser buffering and device playback.

**December 15 baseline `c2c2138` · intermittent reply audio.** A reviewer heard replies cut in and out on laptop audio. In one Cloud Run trace, Gemini delivered 320–360 ms chunks at about 7.5× real time. Simulated playback showed no gaps even with 30 ms of added delay. That trace cannot exclude network or device issues on the original call. A second possible cause is speaker echo triggering the 60 ms speech detector. We reproduced false interruptions with delayed synthetic playback, then retested the [echo gate](../frontend/src/lib/echoGate.ts) with and without a caller. Physical speaker and headphone checks remain open. For a panel demo, use headphones or push-to-talk.

## December 14, 2026 · voice latency retest (historical)

**The 1.2-second target remains open.** [Five consecutive Gemini Live calls](voice-speed.jsonl) through the local gateway passed 50/50 functional checks. Each used ten synthetic questions. No outliers were removed. These checks use stricter signal and financial validation than the earlier call audit. Provider and network conditions varied between runs, so the change in median cannot be attributed to one code change.

| Hands-free result | Previous call audit | Current run | Goal |
| --- | ---: | ---: | ---: |
| First non-silent audio, median | 2,146.5 ms | 2,034.0 ms | ≤1,200 ms |
| First non-silent audio, p95 | 5,805 ms | 3,697 ms | ≤2,000 ms |
| Audio within 1.2 seconds | 0 of 50 | 0 of 50 | Median ≤1,200 ms |
| Cards within 3 seconds | 42 of 45 | 44 of 45 | 45 of 45 |
| Slowest card | 5,101 ms | 6,152 ms | ≤3,000 ms |
| Slowest interruption flush | 214 ms | 46 ms | ≤300 ms |

Interruption flushes took 45, 46, 42, 43, 44 ms on the local socket, measured from replacement input dispatch to local `interrupt_flush`. They exclude device playback and provide no acoustic or echo-cancellation guarantees. On the automatic speech path the median time from endpoint to tool was 879 ms. Local dispatch took 39 ms. The verified result to first audio took 509 ms across 50 measured responses. Across 50 complete traces, subtracting each turn’s dispatch time from its endpoint-to-audio time still leaves a median of 1,565 ms. This diagnostic excludes the entire wait for the speech boundary.

### What changed

- **Push-to-talk.** Releasing the button starts the same scoped, immutable account reads used in hands-free mode. The provider still has to select a tool. A final or settled transcript must support the amount and strategy. Approval and policy checks stay fresh.
- **Faster interruption.** The gateway cancels an in-flight account read on a confirmed speech start. It no longer waits for a Gemini round trip. A late interruption acknowledgement cannot erase the replacement transcript. If the provider goes quiet, the replacement endpoint starts an eight-second watchdog.
- **Reliable playback.** The gateway suppresses premature speech during blocking lookups and strips silent leading packets. Once Gemini signals generation is complete, the watchdog allows buffered playback to finish, with a 20-second cap. An observed 8.45-second playback tail could previously exceed the ordinary eight-second deadline. The stream still needs an explicit completion event.
- **Stricter checks.** The benchmark rejects silent padding, untagged or stale audio, a wrong strategy, either incorrect savings figure, and a reconnect masquerading as an interruption. USD clarification uses a transcript heuristic. Structured checks cannot certify every spoken word or detect all possible hallucinations.

### Push-to-talk evidence

[Measurements and exploratory failures](voice-latency-evidence.json) include five alternating pairs per query. The controlled test simulated the transcript and tool request 500 ms after button release. Loans, payments and policy took 250, 600 and 40 ms. It used the same in-process HTTP transport for each pair. All 15 pairs produced identical provider payloads. The table measures release to verified result sent to the simulated provider. It excludes Gemini's speech generation and the physical device.

| Median time to verified tool result | Before | After |
| --- | ---: | ---: |
| Why the payment changed | 1,107.2 ms | 605.9 ms |
| Most recent payment | 1,109.7 ms | 605.4 ms |
| $5,000 comparison | 758.9 ms | 551.1 ms |

A separate **live** four-turn push-to-talk check passed all four requests. The first non-silent packets arrived in 2,296, 2,669, 1,503 and 1,096 ms, a 1,899.5 ms median. Only the last-payment query met the speech target. All four cards arrived within 1,123 ms. This short run does not establish a general speed advantage over hands-free.

An immediate release clipped the final word of a replacement question in a live trace. Gemini selected the payoff tool but the incomplete transcript could not support the selection. Three attempts failed the evidence check. Sending 200 ms of zero samples in one upstream write before manual end restored the final word without capturing more microphone input. All three subsequent live interruptions returned the eligibility card and speech, with exactly one local flush each. The hands-free sample above started before the final manual acknowledgement and decoder changes. Those changes affect push-to-talk only. Separate live push-to-talk and Chrome checks exercised the final build.

### Decisions and limits

A shorter prompt produced long responses and one unexpected interruption. A 360 ms endpoint saved about 60 ms on fluent speech but split “two thousand … dollars” with 360–400 ms gaps, so both changes were discarded. The retained endpoint passed ten fluent fixtures and four pauses through 400 ms. A 420 ms pause can still split the amount. Use push-to-talk and hold through the entire question when pausing between words.

The hosted model and its network path dominate the delay. On the 6,152 ms comparison outlier, 5,402 ms elapsed between sending the speech boundary and receiving the tool call. Alternative native models, input batching and provider activity detection did not show a repeatable win in small diagnostics. A progress tone, silent PCM, speculative answer or earlier timing origin cannot satisfy the target. Before changing the speech architecture, compare identical fixtures over the same gateway from a second region and require the same evidence, cancellation and speech gates.

At the time of this retest the public preview was on the prior revision. Three read-only public smoke questions produced the expected results. The local build passed the Chrome synthetic-device call and the $5,000 to $2,000 follow-up in both modes. A real microphone, echo cancellation and physical speaker onset still need device testing.

## December 14, 2026 · call failure audit (historical)

Chrome reproduced a dropped call on the original public preview and the local build. Both returned the payment-change card and a final transcript. Neither sent reply audio before the gateway exited. On the preview, the gateway returned the card at 10.842 seconds and the connection error at 19.231 seconds after test start. This failure occurred after successful setup. An earlier revision had separately rejected the default model’s unsupported thinking configuration.

In a small alternating test with identical synthetic speech and temperature 0.2, two of four capped turns needed a readback and zero of four uncapped turns did. One further capped test at default temperature stalled even after readback. This supports removing the 256-token limit but does not establish the cause of every silent response. The gateway now keeps verified text, labels the missing audio and reconnects once without replay. Repeated silence still fails closed. The [controller tests](../backend/tests/test_voice_controller.py) exercise timeouts, unexpected tool requests during readback, transient startup errors and rejected setup.

Chrome scheduled reply audio in a hands-free call using a synthetic microphone device. Separate browser runs carried a typed $5,000 comparison into a spoken $2,000 follow-up in both hands-free and push-to-talk modes. One development run was interrupted by a live code reload and was rerun with the application stable. The local OpenRouter smoke passed all 20 checks. These checks do not measure physical microphone quality, echo cancellation or speaker latency.

### Public preview after deployment

The [preview](https://meridian-demo-k3trjsynja-uw.a.run.app) moved from revision `meridian-demo-00003-dtt` to `meridian-demo-00004-nwz` after local QA. The new revision received 100% of traffic. The service account, Secret Manager references, origin list, resource settings and concurrency matched the prior configuration.

All [four Chrome calls](voice-preview-audit.json) returned a verified card, scheduled audio, a final transcript and a clean end. The payment question ran once with a Web Audio stream and once through Chrome’s synthetic microphone device. The typed $5,000 comparison followed by a spoken $2,000 change ran hands-free on the main URL and with push-to-talk on the project-number URL. The comparison showed $404.40 in projected savings for the shorter term. Both loan and credit-card text requests returned live results. No demo reset, OTP or request confirmation was performed on the public service. Event offsets include page load and are separate from the speech latency benchmark.

[Original error](screenshots/call-before.png) · [Completed reply](screenshots/call-after.png) · [Spoken follow-up](screenshots/call-follow-up.png)

### Five live Gemini calls through the local gateway

[All 50 synthetic turns](voice-call-audit.jsonl) passed the functional checks across five consecutive calls. Each produced audio, the expected cards or USD clarification and no grounding warning. The 50-turn run began after the token and reconnect changes, before subsequent refusal, setup and UI refinements. Separate browser checks cover the final build. The trial checks structured answers and audio arrival. It does not judge every spoken word.

| Check | Observed | Target | Result |
| --- | --- | --- | --- |
| First audio median | 2,146.5 ms | ≤1,200 ms | Missed |
| First audio p95 | 5,805 ms | ≤2,000 ms | Missed |
| Verified cards | 42 of 45 within 3 seconds, maximum 5,101 ms | All ≤3,000 ms | Missed |
| Interruption flush | 208, 141, 201, 160 and 214 ms | All ≤300 ms | Passed |

No turn reached 1,200 ms. The median time from endpoint to tool was 857 ms across 50 turns, local dispatch took 38 ms, and the median tool response to first audio interval was 578 ms across 48 measured intervals. The offline report intentionally exits nonzero for missed timing targets. The earlier failed runs below remain available.

## December 14, 2026 · voice latency release (historical pre-fix baseline)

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

The gateway records the speech boundary, tool selection, transcript checks, dispatch and first PCM after sending the verified result. On the verified read path, the gateway selects the read at the boundary using a locally recognized transcript. The end-to-end clock includes that work. The stages can overlap. Medians from different stages cannot be added to reconstruct median end-to-end latency.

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
3. On macOS with ffmpeg and the system speech synthesizer, `cd backend && uv run python ../scripts/voice_trials.py --dry-run` runs the production endpoint detector against ten synthetic questions and four split-amount fixtures with 320, 360, 380 and 400 ms pauses. Each should produce one endpoint.
4. Grade the current hands-free run locally with `cd backend && uv run --frozen python ../scripts/voice_trials.py --report ../docs/voice-speed.jsonl`. A nonzero exit indicates a failed gate, even when the functional checks pass.

## Hosted checks

These commands send only the prepared synthetic prompts to configured providers and can incur usage charges. Put the appropriate keys in the project root .env and restart `make dev`. Override OPENROUTER_MODEL and GEMINI_MODEL if your account requires different supported models. Defaults are `openai/gpt-4.1-mini` and `gemini-3.8-live`. A configured key does not guarantee model access.

Run from the backend directory while the server is listening on port 8000.

```bash
uv run python ../scripts/smoke.py --live
uv run python ../scripts/voice_trials.py --live --count 10 --runs 5 > /tmp/meridian-voice.jsonl
uv run python ../scripts/voice_trials.py --report /tmp/meridian-voice.jsonl
```

The first command requests 20 text turns, checking the evidence and provider mode. Two consecutive degradations stop the run. The second streams synthetic 16 kHz microphone input through the gateway. It reports setup separately and measures from the end of the synthetic utterance to the first tagged PCM packet with at least 24 samples at or above −50 dBFS. This excludes silent padding and single clicks. The interruption trial changes intent during a deliberately slow payment lookup. Inspect every pass flag, skipped case and grounding warning. The third command grades the full sample offline. Keep failed and incomplete trials. Save only timings and categorical results.

## Audible acceptance

Use an isolated synthetic session and headphones. Start a call, ask why the payment changed, compare $5,000, type the $2,000 follow-up, and ask the assistant to repeat the revised options. Interrupt a slow lookup, then request the revised prepayment. Confirm on screen, enter the inbox code privately and check that only the correct ticket is read once. Repeat with laptop speakers and then push-to-talk. Check that the assistant never hears its own voice as a new request.

For each observation note device, model, end of speech, first audible reply, first verified answer, interruption onset and audible stop. Browser scheduled time starts at the first tagged turn event. It is a software metric. Report sample count, individual values, median and range separately from audio playback judgments. Targets of 1.2 seconds to first speech, 3 seconds to a tool answer and 300 ms for interruption remain hypotheses until measured.
