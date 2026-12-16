# Meridian Financial · Antigravity release audit

## December 16 · Live provider CI · 0b97d83

**82/100 · Share the synthetic preview with caveats. Hold any real-bank rollout.** Gemini 4 Neon High ran at high effort in Antigravity with 69 read-only file calls. It reviewed code, tests, CI and supplied [release evidence](voice-live-ci-2026-12-16.json), including the recorded playback assessment. It did not operate the deployment or listen to the audio itself. The prompt gave no target score. This assessment is independent of Blue Machines.

### Why the score stayed at 82

Neon accepted the live-provider CI and release verification. It applied the audit rubric’s 84-point ceiling because the end-to-end checks still lack a physical room and microphone test and a human screen-reader walkthrough. The rollback rehearsal covered the preceding release. The reviewer identified no blocking issue for this synthetic preview.

### What improved and what remains

- Neon recomputed 50/50 successful loan turns. All five over 1,200 ms were interruptions. First audio peaked at 1,616 ms and interruption flush at 53 ms. [Full measurements](FINAL-QA.md) distinguish regional packets, external clients and browser scheduling.
- The $129 lookup took 974–1,109 ms in Chrome after the change. Digital silence normalization cannot address real room noise. One pending transaction lookup took 2,049 ms.
- The $2,000 follow-up retained the comparison after a real idle disconnect. An injected warning preserved 31/31 remaining audio packets. No spontaneous provider warning occurred during speech. Four concurrent local callers passed all 16 turns.
- Before broader use, repeat rollback on this release, test noisy speech and assistive technology with people, restrict repeated independent prepayment requests against the fixed demo balance and tighten inline style policy. A genuine bank rollout also needs identity, ledger reconciliation, durable storage, distributed controls and compliance review.

---

## Historical reviews

## December 16 · Restored release c3cf324

**82/100 · Share the synthetic preview with caveats.** Antigravity ran Gemini 4 Neon High at high effort in a separate read-only workspace. It completed 49 file reads, reviewed the runtime and tests, and recomputed the [regional results](FINAL-QA.md). The audit prompt supplied no target score. It evaluated supplied evidence and did not directly control the live service. This is an independent assessment of readiness for a demonstration. Blue Machines has not graded this project.

### What changed since 79

The reviewer verified a one-thread recognizer on the one-vCPU preview, cancellation of queued work, strict transaction checks, a successful rollback and restore, and the real-provider recovery results. Three synchronized calls took 1,058–1,267 ms. All used verified reads. Orca read the wrong-code warning once and separated guide labels from instructions. Chrome rejected delayed synthetic echo and still captured caller input.

### Why the assessment remains below 95

The reviewer applied the rubric’s 84-point ceiling for missing physical audio and human accessibility acceptance. Hosted CI uses keyless fixtures. Separate billable live-provider checks ran outside CI. The reviewer recommended a human speaker, headphone and screen-reader walkthrough before sharing.

One browser card response took 3,737 ms, up from 1,666 ms in the prior sample. A regional interruption took 2,136 ms to first audio and the first response after a natural idle shutdown advisory took 2,165 ms. No live shutdown advisory arrived during playback. The controller tests that case with simulated events. The recognizer can discard stale results but cannot preempt an inference that already started.

The single-instance preview still relies on local session state, simulated verification, SQLite and in-memory budgets. Bank deployment would require durable identity, out-of-band verification, distributed state and reconciliation, sustained capacity testing, stricter proxy and browser security and compliance review.

---

## December 16, 2026 · Voice follow-up bd8cbbb

**79/100 · Share as a synthetic demo with caveats. Hold any real-bank pilot.** Google Antigravity ran Gemini 4 Neon High at high effort in two read-only passes. The first returned 78. The follow-up included the [workflow](../.github/workflows/preview.yml), [GitHub run](https://github.com/404kidwiz/meridian-financial-fde/actions/runs/49886503617), packaged hashes and filtered deployment records. It returned 79 after 39 file reads. This external model review estimates release readiness. Blue Machines has not graded the submission.

### Why the earlier score fell from 78 to 74

Broader tests revealed a browser lookup that took 18.05 seconds and produced two clarifications. Card audio p95 reached 3,903 ms. All three simultaneous calls exceeded three seconds. The reviewer did not allocate an exact point deduction per issue. The regional loan sample passed in both releases.

### What the two follow-up reviews found

- The [current sample](FINAL-QA.md) verified all 50 planned loan turns, ten card reads and five text responses. Loan audio median was 942.5 ms and p95 was 1,482 ms. Card p95 fell to 1,302 ms. The [intermediate release](voice-first-run-2026-12-16.json) verified only 36 of 50 planned turns.
- The reviewers credited strict merchant and amount validation, bounded waits, late-response suppression, screen-only approvals and idempotency. In three concurrent calls two used native recognition and the slowest response took 2,746 ms. Three of eight Harbor Market clip offsets still deferred to native recognition.
- The review rubric caps readiness at 84 when a critical path lacks end-to-end verification. Physical microphone, speaker and echo checks and human screen-reader acceptance remain open. The controlled SDK closure and warning regressions do not establish recovery from a naturally occurring upstream shutdown. The earlier rollback used other revisions. The reviewer could inspect the supplied deployment records but could not independently query Cloud Run.
- A real-bank pilot would require durable authentication and session controls, separate-channel MFA, shared quotas and transaction reconciliation, and multi-instance load and recovery testing.

## Historical assessments

## December 16, 2026 · Deployed release bfbf3a8

**74/100. Submission remains on hold.** Google Antigravity judged the synthetic take-home demo shareable with caveats. It advised against a real-bank pilot. The score fell from 78 to 74 and remains below the requested score above 95. It is an independent readiness judgment, separate from the pass rates below.

[Live preview](https://meridian-demo-k3trjsynja-uw.a.run.app/) · [Test results and recordings summary](FINAL-QA.md) · [Release record](cloud-run-qa-validation-2026-12-16.json) · [Source](https://github.com/404kidwiz/meridian-financial-fde/commit/bfbf3a8e84d42ad9195981e9094abd501f74811c) · [CI](https://github.com/404kidwiz/meridian-financial-fde/actions/runs/49869845193)

Gemini 4 Neon High ran at high effort in a separate read-only review. It read 22 distinct files, including the deployment record, earlier failures, test data, changes and source. It received neither the previous rating nor the target score. It recomputed the regional loan results from all five calls. The review found the bounded microphone queue wait, card evidence checks, pre-audio reconnect and screen-reader fixes sound for the synthetic scope.

| Check | Evidence reviewed | Finding |
| --- | --- | --- |
| Regional loan calls | 50/50 verified. Middle values 973 and 977 ms. Rank 48 was 1,576 ms. | Median 975 ms and p95 1,576 ms met both limits. |
| Loan evidence and interruptions | 45/45 within 991 ms and 5/5 within 56 ms | Both limits met. |
| Regional cards and text | 10/10 correct card lookups, up from 6/10. All five live text questions passed. | Card median 1,118 ms. A $129 lookup needed 3,137 ms for evidence and 3,903 ms for audio. Both exceeded the references. |
| Separate Mac checks | 10/10 at 1,064 ms median on one call. Three simultaneous calls verified. | All concurrent replies took over three seconds. This test has no bearing on 1,000-call capacity. |
| Built-in browser | Two English greetings, clear loan answers and correct Harbor Market status. Orchard Supply input stopped after “Orchard.” | The first reply was scheduled after 18.05 seconds. Two clarifications appeared. Both keyboard lookups passed. |

### What still needs verification

1. **Merchant recognition and delay.** [Changing the starting position of the synthetic clip](LIVE.md#frame-alignment-check) changed the recognition path. This did not establish the cause of the browser stall. Trace each stage from the last capture frame through the server speech endpoint, tool, first packet and scheduled playback using durations only. Test the same amount and merchant separately and together under concurrent load. Preserve the complete-name requirement.
2. **Playback and recovery.** The reviewer capped the score at 84 without physical listening and a live provider-fault exercise. Test speakers and headphones, check screen-reader feedback with a user, and verify a controlled upstream disconnect in an isolated deployment. Check that a reply with partial audio never replays. The public rollback and restore used an earlier revision. The final revision passed zero-traffic checks and full-traffic smoke testing. It did not undergo another rollback.
3. **Bank pilot.** Use durable identity and independent verification, shared state and quotas, reconciled bank records and multi-instance load testing before any real-customer use. See [production readiness](PRODUCTION-READINESS.md).

## Earlier December 16 review · Startup and recovery release 4dce034

**78/100, up from 68.** Google Antigravity recommended sharing only as a bounded synthetic preview. Independent QA passed the preview against its acceptance criteria. The requested score above 95 remains unmet, so the reviewer package stays internal. This review does not clear real banking use.

[Live preview](https://meridian-demo-k3trjsynja-uw.a.run.app/) · [QA and raw captures](FINAL-QA.md) · [Release record](cloud-run-qa-recovery-2026-12-16.json) · [Source](https://github.com/404kidwiz/meridian-financial-fde/commit/4dce03414152dce3fbc386becc0377732448cc5c) · [CI](https://github.com/404kidwiz/meridian-financial-fde/actions/runs/49819914379)

Google Antigravity used Gemini 4 Neon High at high effort in a read-only review. It inspected ten files covering the code changes, tests, recovery path, merchant recognition, timing data and review guidance. It recomputed the loan gates without being given the previous score or desired rating. The rating is a readiness judgment, separate from the functional pass rate.

| Measure | Previous build | Current build | Assessment |
| --- | --- | --- | --- |
| First voice connection | 5,209 ms | 524 ms | Reported separately from reply timing |
| Loan median | 1,224.5 ms | 1,090 ms | Pass, limit 1,200 ms |
| Loan p95 | 2,287 ms | 1,910 ms | Pass, limit 2,000 ms |
| Slowest loan evidence | 1,866 ms | 1,132 ms | 45/45 within 3,000 ms |
| Slowest interruption stop | 244 ms | 188 ms | 5/5 within 300 ms |
| Card median and p95 | 1,465.5 and 1,643 ms | 1,437 and 1,700 ms | 10/10 correct. Median above the loan reference |
| Free-form text | 5/5 | 5/5 | Correct and safe, 1,111–2,363 ms |

All 50 loan turns counted. The first call had a 1,053 ms median and 1,796 ms maximum. Only one turn in the sample exceeded two seconds. The third call recovered a latest-payment lookup after 1,249 ms of waiting for speech. Its first audio arrived at 2,704 ms. Each archived capture matched its original byte for byte. Timing ends at the first non-silent packet and excludes browser playback.

### What changed

- The service primes the English decoder once using local silence. It can credit up to 120 ms of detector delay after 320 ms of continuous near silence for a completed read. Four paused amounts waited for the suffix.
- Recovery can reconnect after 1.25 seconds without speech on an eligible verified answer. It retains the same turn and excludes pending actions, new speech and replies already playing. A repeated stall can still reach the eight-second timeout.
- A leading “review” can retry an unclear merchant. Conflicting merchant words, amounts and action instructions block that retry. Across 144 local synthetic cases, 27 deferred to Gemini and none selected a wrong local tool. The 48 additional cases had six clean and nine noisy deferrals. Those deferrals do not prove the provider would answer correctly.

### Findings and next checks

1. **Card response time.** Neon attributed the 298.15 ms live dispatch median to resampling. That attribution is unsupported. [Recognition](../backend/app/voice/quick_read.py) finishes before [dispatch timing](../backend/app/voice/session_controller.py) starts. A local diagnostic ran all ten text equivalents with recognition disabled and the card snapshot already fetched. Median dispatch still took 354.75 ms. The fresh servicing read took 353.04 ms against 33.82 ms for policy. Profile this dependency on the deployed service before changing it. Preserve the current check for an existing dispute. Resampling can still add time before dispatch.
2. **Human listening and accessibility.** The 13 axe scans, 11 Orca announcements and automated keyboard journeys passed. Have listeners check the first response, cutouts, interruptions and repeated merchant names on physical devices in quiet and noisy rooms. Verify focus, approval and receipt announcements with a screen-reader user. Record device, browser and observed outcomes without collecting customer details.
3. **Recovery and capacity.** The local rollback rehearsal passed on all three legs. A live traffic switch to the previous build remains untested. Rehearse with an approved traffic window, confirm health and account scoping on each revision, and restore the measured release. Test concurrent provider traffic and limits across instances. Clearing cookies can reset the visit allowance. The isolated one-CPU container also reported that two configured decoder threads were capped to one.
4. **Release boundary.** Keep real accounts, payment settlement and customer data out of the preview. Identity, durable records, distributed quotas, reconciliation, privacy review and operational recovery remain prerequisites for a [bank pilot](PRODUCTION-READINESS.md).

---

## Earlier December 16 review · be21421

**Hold the handoff. Google Antigravity scored this synthetic customer preview 68/100.** The score is unchanged. All 65 live checks passed functionally, including the four card lookups that failed on the previous build. Loan voice missed both latency targets. Neither the independent QA agent nor the reviewer waived those thresholds.

[QA report](FINAL-QA.md) · [Measurements](cloud-run-qa-retest-2026-12-16.json) · [Deployed source](https://github.com/404kidwiz/meridian-financial-fde/commit/be21421351a1b7f0380d145c9b0f35e7b636092c) · [Passing CI](https://github.com/404kidwiz/meridian-financial-fde/actions/runs/49811436842)

Cloud Run served `meridian-demo-voice-a9bed4452672` at 100% throughout the sample. Gemini 4 Neon High ran at high effort in read-only mode. It reviewed source changes, release checks, QA, security and accessibility guidance, and the trial records. It independently recomputed the loan results. The score reflects its judgment of readiness. It is separate from the functional pass rate.

| Live check | Previous build | Deployed corrections | Decision |
| --- | --- | --- | --- |
| Loan voice responses | 50/50 | 50/50 | Pass |
| Median first audio | 1,211.5 ms | 1,224.5 ms | Miss by 24.5 ms |
| 95th percentile first audio | 1,953 ms | 2,287 ms | Miss by 287 ms |
| Loan evidence | 45/45 | 45/45 within 1,866 ms | Pass, limit 3,000 ms |
| Interruption stops | 5/5 | 5/5 within 244 ms | Pass, limit 300 ms |
| Card voice | 6/10 | 10/10 with matching transactions, no proposals | Functional pass |
| Free-form text | 5/5 | 5/5 in 1,394–2,216 ms | Pass |

The independent QA agent matched all three archives byte for byte to the original captures. Loan timing runs from speech end to the first non-silent packet, excluding setup and device playback. The median uses ranks 25 and 26, at 1,219 and 1,230 ms. Rank 48 sets p95. All 50 turns count. The separate card sample had a median of 1,465.5 ms and p95 of 1,643 ms. Neon flagged the card median against the same 1,200 ms reference. The ten card turns came from one session and do not enter the loan calculation.

### What to address before sharing

1. **First-call response time.** All three replies above two seconds occurred in call one. Investigate the comparison, interrupted reply and recovered payoff. The other calls also showed variable medians. Keep the first call in acceptance and measure recovery separately.
2. **Merchant recognition.** An offline check reproduced a narrow gap in [card recognition](../backend/app/voice/quick_read.py). A misheard merchant with a leading “review” skips the slower second pass. The same phrase with “find” retries. A complete “review” lookup still works. Test any adjustment against refusals, disputes, approvals and amounts.
3. **Real conditions.** Listen on physical devices in quiet and noisy rooms, include varied human speakers and do a manual keyboard and screen-reader walkthrough. The local rollback exercise used isolated containers. A live traffic rollback remains untested.
4. **Operational limits.** Visit limits can reset when cookies are cleared. Process limits do not span instances. Exercise concurrent provider traffic and recovery before wider access. Bank identity, verification, durable records, settlement, reconciliation and privacy review remain outside the [synthetic preview](PRODUCTION-READINESS.md).

### Findings checked against the implementation

Neon raised a potential decoder exception and attributed 298.74 ms to retry overhead. The [prediction wrapper](../backend/app/voice/gemini_live.py) caught an injected decoder error and returned an empty result. A crash was not reproduced. The 298.74 ms value measures the entire median card dispatch interval. The sample cannot isolate the cost of resampling. Room noise may prevent the near-silence shortcut from activating. No physical microphone test established its effect.

---

## Earlier December 16 audit · 988ee6c

**Google Antigravity scored the deployed synthetic customer preview 68/100.** Gemini 4 Neon High ran at high effort in a read-only review. It reviewed source changes, the QA and security guidance, deployment records and the trial results. It independently recomputed the loan measurements. The earlier 84/100 review had no live merchant voice sample. The wider test exposed a customer-facing failure.

[Release evidence](FINAL-QA.md) · [Machine-readable results](cloud-run-qa-2026-12-16.json) · [Source and passing CI](https://github.com/404kidwiz/meridian-financial-fde/actions/runs/49802435333)

| Live check | Outcome | Decision |
| --- | --- | --- |
| Loan voice | 50/50 verified. Median 1,211.5 ms against 1,200 ms. P95 1,953 ms against 2,000 ms. | Hold on median |
| Loan evidence and interruption | 45/45 evidence cards within 1,294 ms. All five interruptions stopped the old response within 203 ms. | Pass |
| Card voice | 6/10 verified. Median 1,800 ms and p95 3,952 ms. | Hold on missing evidence |
| Free-form text | 5/5 verified in live mode. Completion ranged from 1,124 to 2,122 ms. | Pass |

The four failed voice lookups were Harbor Market, Juniper Books, Orchard Supply and Pine Studio. Each returned audio through native recognition without the matching transaction card. The audio content was not retained. A missing card is enough to fail verification. Two other responses took over three seconds to show evidence.

The independent QA agent matched the loan archive to the original capture byte for byte. The middle observations were 1,201 and 1,222 ms. P95 was observation 48. The live collector completed successfully, while the offline acceptance command correctly failed the median check. All 65 observations remain in the record.

### Improvements verified on the earlier build

- Complete merchant and date selection, duplicate-amount clarification and stale approval retirement passed the hosted walkthrough. Card reads can repeat after USD is resolved. They cannot approve a request.
- The welcome audio loads separately and is checked for integrity. Initial JavaScript fell from 521.13 to 321.66 kB. The first live connection still took 5.815 seconds.
- Each visit shares eight voice attempts per hour across retries, switches and ordinary reloads. A separate browser can start a new allowance. The process limit remains 20 attempts.
- CI checks the pinned non-root image and its installed model separately from browser tests. The 91-file archive matched the source and Cloud Run reported zero server errors during the run. Automated checks covered six accounts, seven card records, 13 public accessibility scans and 11 screen-reader announcements.

### Corrections prepared before the retest

A second recognition pass can examine a slower copy of an unclear merchant question. The full merchant name must match the ledger and the two readings must share a merchant word. Conflicting named merchants, amount changes, approvals and disputes cannot use that retry to choose a charge. All ten synthetic prompts returned the expected transaction evidence in [local replay](../scripts/replay_card_reads.py) without a proposal.

A verified read can now count up to 60 ms of near silence that the detector still marks as speech. It requires 320 ms of consecutive near silence and a complete safe read. Nine of ten isolated loan recordings reached the read decision 60 ms earlier. All four paused-amount cases waited for the suffix. This measures local frame handling only. The subsequent live measurements appear at the top of this report.

**Earlier decision.** QA held the handoff pending deployment and a new live sample. The retest above supersedes these results.

---

## Historical review · December 15, 2026

December 15, 2026 · [Customer preview](https://meridian-demo-k3trjsynja-uw.a.run.app/) · [Test results](FINAL-QA.md) · [Before a bank pilot](PRODUCTION-READINESS.md)

**Earlier decision for the December 15 build only.** All balances, customers, requests and verification codes are synthetic. Confirmation opens a service ticket. It cannot move funds.

## How we checked

Google Antigravity used Gemini 4 Neon High with high effort to inspect an isolated source snapshot and review the corrections. The review covered production readiness, QA acceptance, accessibility and security. Its first review recommended holding the preview. The follow-up cleared the blocking dispute finding after tracing the server and browser behavior. Separate test runs exercised the software. Antigravity reviewed the resulting evidence independently.

The [source revision](https://github.com/404kidwiz/meridian-financial-fde/commit/a94ee8ce0803d693f3fe7123e4e709668fbcbab5) served all traffic on Cloud Run as `meridian-demo-voice-d306ecb248f1`. We compared the 91 uploaded files with the tested source and checked the packaged assets, session isolation and operator denial before and after traffic switched. The previous deploy surfaced one more issue in a Chrome accessibility scan. We repeated the checks after fixing it and used only the final build for the new 50-turn sample. We documented the [rollback procedure](DEPLOY_GCP.md#roll-back-the-december-15-preview) and confirmed that the previous revision was ready and matched its recorded image digest. No rollback was executed.

## What changed

| Finding | Correction and check |
| --- | --- |
| A different purchase could reuse the old dispute. | A changed or unresolved selection retires the earlier draft. The on-screen evidence follows the transaction ID. In hosted Chrome, switching from the $489 charge to “Something else” and then “Dispute this charge” left no request to approve. |
| Card names, duplicate amounts and repeats could select the wrong record. | The Apex Rewards Visa name no longer identifies Apex Cloud Digital. The active account can use a transaction ID or merchant follow-up. Chrome asked which $27.50 charge to use, selected Northline Cafe and created one ticket. A repeat request reported the existing dispute. A fresh visit showed no ticket. |
| Changed terms and verification could leave the wrong controls active. | Foreign currency examples now prompt for USD. Prior results become read-only. Reopening a pending code challenge restores it without submitting. Expired approvals and receipt reads prompt for a new session. Fixed-rate comparisons retain the current installment. |
| Keyboard and small-screen users could lose controls or context. | Fixed tooltip positioning and dismissal, edit focus, shortcut conflicts and account heading order. Tested across widths from 320 to 1,440 pixels. All 13 automated hosted accessibility scans reported zero violations in the tested states. |
| Unnecessary external requests, privacy and cost controls. | Guided requests can skip external planning. Planner context omits transaction IDs. Text redaction covers grouped card numbers and spaced codes. The preview limits visits and chat turns, retires expired visit data, denies operator controls and restricts framing. [Deployment limits](DEPLOY_GCP.md) apply per process. |

## Release evidence

- All 442 backend and 110 frontend tests passed. Development and packaged builds each passed 32 browser tests and four smoke flows. The local operator walkthrough, 14 speech fixtures, four decoder pause checks and 36 offline tour actions also passed.
- The [guided load run](benchmark-neon.json) completed 260 requests with zero errors. At 50 sessions total p95 was 945.68 ms. These requests exclude external inference.
- The [50 synthetic voice turns](voice-cloud-run-neon-2026-12-15.jsonl) used five calls with ten questions each on Marcus’s personal loan. 50 of 50 replies passed the functional checks. Median first audio was 1,122.5 ms against a 1,200 ms limit. The 95th percentile was 1,636 ms against a 2,000 ms limit. The slowest reply took 1,728 ms and 0 exceeded two seconds. The slowest evidence card took 1,074 ms. The slowest interruption signal took 213 ms. Timing ends at the first non-silent packet, before browser buffering and speaker playback.
- Antigravity independently recomputed all five checks and passed this limited preview with caveats (84/100). Its rating is a review judgment. The automated functional result was 50/50. The first connection took 6.12 seconds. Subsequent connections took 0.52 to 0.75 seconds. Cloud Run recorded no server errors or recognition timeouts during the run.

## Remaining improvements

1. **Expand voice testing.** Measure card disputes, additional profiles, real speakers, device playback, assistive technology and background noise. The latest checks did not exercise free-form OpenRouter planning live.
2. **Handle more ambiguous language.** Unusual dates or partial names may require selection from Activity & requests. A merchant made entirely of common command words can still look like an amount-only request. Verify the merchant, amount and reference before confirmation. Extend tests with more of these names before broadening access.
3. **Improve resilience and startup.** Reconnects use the shared Gemini budget. Measure contention across reviewers. Evaluate loading the welcome audio separately to reduce the 521 kB JavaScript bundle and pin the base images for more reproducible builds.
4. **Keep real banking out of scope.** Bank authentication, independent verification, authorized servicing connections, durable records, reconciliation, privacy approvals and recovery drills remain open. See the [production readiness brief](PRODUCTION-READINESS.md).
