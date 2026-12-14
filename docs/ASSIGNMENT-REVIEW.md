# Meridian assessment against the engineering challenge

**December 14, 2026 · Independent architecture review**

**Recommendation.** Demonstrate the integrated loan and card flows, including a live handoff. Keep the Guided path available. The implementation has evidence for each challenge. Long-call reliability and physical audio still need separate acceptance. This review evaluated the assignment brief, the revision 5 plan, the source and the recorded results.

## What to show the panel

| Challenge | Demonstration | Evidence and boundary |
| --- | --- | --- |
| Customer experience | Start a loan comparison, change the amount, submit a request and find the receipt. Investigate failed payments, then compare two borrowers’ payoff eligibility. | The [walkthrough](WALKTHROUGH.md) and [journey tests](../backend/tests/test_e2e_journeys.py) cover three loan journeys and a card dispute. The two-minute first visit remains a usability goal. |
| Accurate answers | Open Sources. The prior $789.19 installment rose by $6.20 to $795.39. A separate $35 fee brought December’s total to $830.39. | [Loan tools](../backend/app/domains/loans/tools.py) reconcile schedule, ledger and [policy](../backend/app/mock_enterprise/policies.yaml). [Decimal schedules](../backend/app/domains/loans/calculators.py) compare payment and term changes. Daily accrual and future rate resets are outside the illustration. A rupee amount requires USD clarification. |
| Live voice | Compare $5,000 in text and ask about $2,000 by voice. Interrupt a slow lookup with a different intent. Check that the old result cannot be submitted. | [Voice controller](../backend/app/voice/session_controller.py) and [browser client](../frontend/src/lib/voiceClient.ts) share turn generations. [Hosted evidence](LIVE.md) distinguishes synthetic speech, received audio and the unmeasured acoustic experience. |
| Enterprise actions | Simulate an unavailable payment ledger. Recover, then confirm one request and inspect its status. | [Five service domains](CONTRACT.md) use asynchronous HTTP. Loans and cards share a core. [ActionGuard](../backend/app/platform_core/action_guard.py) checks approval and step-up. The [transaction](../backend/app/mock_enterprise/db.py) records one ticket and audit event. No funds move. |
| Reusable platform | Compare [loan](../workflows/personal_loans.yaml) and [card](../workflows/credit_cards.yaml) declarations. Show the common escalation action, then change the prepayment minimum. | A [typed manifest](../backend/app/platform_core/workflow_pack.py) drives tool descriptions and dependency lists. Both channels use the [registry](../backend/app/platform_core/tool_registry.py), proposals, receipts and tracing. The [policy rehearsal](../backend/tests/test_workflow_extension.py) checks stale approvals and preserved receipts. |

## Decisions to defend

1. **Where configuration ends.** A rule value can change with its version and a catalog reload. A new calculation needs registered Python code and tests. A third product also needs authorization, account selection and UI routing changes. The two-product allowlist is explicit.
2. **How to read the numbers.** The [load report](PERFORMANCE.md) measures Guided text at 1, 10 and 50 concurrent sessions. The [hosted trials](LIVE.md) exercise different infrastructure. A card, first received PCM, first audible word and complete answer have different timestamps. Count an interrupted or timed-out turn as such even if the next call succeeds.
3. **How to scale.** At 1,000 sessions asking once per 15 seconds, expect about 67 turns/s and 200 reads/s at three reads per turn. A 500 ms mean implies roughly 100 concurrent reads before bursts and retries. Continuous 16 kHz mono PCM16 costs 32 MB/s on the incoming browser leg alone. Validate provider quotas, socket lifetime, queue depth and tail latency under mixed traffic. The [capacity design](ARCHITECTURE.md#sizing-for-1000-conversations) moves ownership and generation checks into shared state, and writes into durable transactional storage. The single worker's session cap is no throughput guarantee.
4. **What stays private.** Demo identities and same-screen codes illustrate control flow. Production needs enterprise identity, separate verification and protected operator access. The [Cloud Run template](DEPLOY_GCP.md) is illustrative. The single image serves the UI and API on one origin, a deliberate packaging change from the two-image plan.

## Verification scope

The independent run passed 116 tests in a disposable source copy without provider credentials. It covered the domain, calculator, journeys, packs, policy extension, voice controller, voice routes, upcoming payment and [interview drills](INTERVIEW.md). The voice tests here use simulated transport. Current release totals are in [QA](QA.md).

A probe initially routed an upcoming EMI question to help. The new [next-payment read](../backend/tests/test_next_payment.py) now distinguishes the scheduled amount from the total due. Marcus owes $830.39 including the separate fee. Elena’s installment and total are both $584.20. The schedule has no exact due day, so the assistant states that limitation. The same read is declared for text and voice only on the loan workflow.

Use the [run guide](../README.md) and the supplied source for reproduction. The review did not exercise a physical microphone, a public deployment, or 1,000 simultaneous conversations.
