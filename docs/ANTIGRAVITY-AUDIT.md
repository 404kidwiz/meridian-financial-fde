# Meridian Financial · Antigravity release audit

## December 16, 2026 · Hold the handoff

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

## Improvements verified on Cloud Run

- Complete merchant and date selection, duplicate-amount clarification and stale approval retirement passed the hosted walkthrough. Card reads can repeat after USD is resolved. They cannot approve a request.
- The welcome audio loads separately and is checked for integrity. Initial JavaScript fell from 521.13 to 321.66 kB. The first live connection still took 5.815 seconds.
- Each visit shares eight voice attempts per hour across retries, switches and ordinary reloads. A separate browser can start a new allowance. The process limit remains 20 attempts.
- CI checks the pinned non-root image and its installed model separately from browser tests. The 91-file archive matched the source and Cloud Run reported zero server errors during the run. Automated checks covered six accounts, seven card records, 13 public accessibility scans and 11 screen-reader announcements.

## Local corrections awaiting live verification

A second recognition pass can examine a slower copy of an unclear merchant question. The full merchant name must match the ledger and the two readings must share a merchant word. Conflicting named merchants, amount changes, approvals and disputes cannot use that retry to choose a charge. All ten synthetic prompts returned the expected transaction evidence in [local replay](../scripts/replay_card_reads.py) without a proposal.

A verified read can now count up to 60 ms of near silence that the detector still marks as speech. It requires 320 ms of consecutive near silence and a complete safe read. Nine of ten isolated loan recordings reached the read decision 60 ms earlier. All four paused-amount cases waited for the suffix. This measures local frame handling only. The live median and the score have not changed.

**Release decision** — Keep the handoff on hold until a corrected build passes a new authorized live run and review. No waiver was applied. The fixes above remain local. There was no second paid sample. Real microphone and listener checks, manual assistive-technology testing, concurrent provider load and a rollback rehearsal remain open. Bank integration and real financial data remain outside this preview.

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
