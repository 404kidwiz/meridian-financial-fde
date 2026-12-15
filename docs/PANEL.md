# Meridian · eight-minute panel demo

Marcus wants to understand a higher payment and decide whether to make an extra one. This route takes him through the guided approval first. Use the [alternate technical walkthrough](WALKTHROUGH.md) if the panel wants to compare borrowers.

## Before sharing the screen

Use a fresh synthetic Marcus Vance loan session on the local build with operator tools enabled. Check that Failures is set to **Normal**. Keep Engineering closed. Have Chrome, headphones, the [timings](FINAL-QA.md), both [loan](../workflows/personal_loans.yaml) and [card](../workflows/credit_cards.yaml) manifests, and a [disposable edit copy](INTERVIEW.md) ready. Leave credentials and provider consoles off screen.

Before the live call, open **Check audio**. Choose **Play test tone**, then **Test mic** and speak. Check that the meter moves and that the mic turns off. The [local check](screenshots/neo-check-audio.jpg) works without starting a Gemini session. For room echo, try headphones or push-to-talk.

**If the microphone or provider fails**, end the call and type the same question. Say “I’m continuing in the same workspace using text.” If starting from scratch without keys, use **Start guided demo**. The guide supports the entire comparison and approval. Describe only the channel the audience can see.

## The run of show

### 0:00–1:15 · Reconcile the bill

Select **Start guided demo**. Open **Sources** on the payment explanation and point to the three numbers.

> “Marcus used to pay $789.19. His rate reset added $6.20 to the scheduled payment. That brings it to $795.39. The separate $35 ACH fee takes December’s bill to $830.39. The distinction matters because the extra $35 is a carried fee. It doesn’t belong in every future installment.”

Show the two $5,000 options. Point to the estimated $908.90 in interest savings for a shorter term. Pause so the panel can inspect the evidence.

### 1:15–2:15 · Correct the amount by voice

Start a call, wait for **Listening**, then ask **“What if I pay two thousand dollars instead?”** The keyless equivalent is **Compare $2,000**. Allow the answer to finish before narrating.

> “I changed just the amount. The earlier comparison is still visible, but its controls are retired. The shorter term now saves three months and an estimated $404.40. If Marcus wants a lower regular payment, that option projects $707.13 a month.”

Point to the active amount. End the call before narrating further. No request exists yet.

### 2:15–3:15 · Require authorization

Select **Prepare request → Review and confirm**. Check the masked account, $2,000 amount and **Reduce term**. Select **Confirm request**, type the demo code from the on-screen inbox into the protected form, then **Verify and submit**. Close the guide with **Done**.

> “The estimate was read-only. Marcus explicitly requested a review, approved these terms and completed a simulated verification step. Now we have one servicing ticket. Principal is still $18,023.23. No money moved.”

### 3:15–4:30 · Interrupt a slow lookup

Open **Engineering → Failures → Slow payments**. Close the drawer. Start a fresh call with headphones, enable **Interrupt by voice**, wait for **Listening** and ask **“Show failed payments in the last six months.”** When the checking status appears, interrupt with **“Actually, am I eligible for early payoff?”** Wait for the eligibility evidence, then end the call.

> “The old read was still running when Marcus changed his mind. The gateway retired that turn. Even a late response has to match the current generation before it can update the screen.”

For a text rehearsal, select **Check failed payments** and immediately enter **“Check my last payment”** during the pending state. Look for **Stopped** and the successful November 1 payment of $789.19. This shows text cancellation. Voice interruption has [separate measurements](LIVE.md).

### 4:30–5:30 · Fail a dependency and recover

Choose **Payments unavailable**, close the drawer and select **Check failed payments**. Open **Engineering → Trace**. Point out the retry and missing evidence. Return to **Failures → Reset faults**, close the drawer, then **Retry**.

> “An unavailable ledger doesn’t mean zero failed payments. Meridian identifies the missing information. After recovery we can see two failures, their different causes and the fee review.”

### 5:30–6:30 · Reuse the platform

Choose **Dispute a charge** for Marcus. Inspect the $489 Apex Cloud Digital transaction. Select **Dispute this charge → Review and confirm → Confirm request**. Refresh with **Check request status**.

> “Cards use a different policy and different data. The same approval and receipt logic handles this request. The $489 dispute needs confirmation and stays below the demo’s step-up threshold. A ticket means the review was requested.”

### 6:30–8:00 · Defend the measurements and offer a change

Show **Engineering → Audit** and the [December 15 release checks](FINAL-QA.md). The [December 14 retest](FINAL-QA.md#historical-submission-retest) used an earlier build. Keep the standard ten questions separate from repeated currency checks.

> “All ten questions in the December 15 call retest passed. Median time to first audio was 1.596 seconds against our 1.2-second goal. All nine evidence cards arrived within 1.268 seconds. When we interrupted a slow lookup, the client received the flush signal in 44 milliseconds. That measures cancellation inside the app. A listener may hear a longer delay.”

Open the two workflow manifests side by side.

> “We measured 50 concurrent Guided sessions. A thousand simultaneous conversations is a sizing exercise. I’d separate live connections from durable approvals and validate provider quotas under mixed traffic. If you give me a new rule, I’ll show you where it belongs and the test that proves what changed.”

## Questions to expect

| Panel question | Short answer |
| --- | --- |
| Why two models? | OpenRouter selects tools for text. Gemini Live streams audio and calls tools through the server. Both use the same account scope, [tool registry](../backend/app/platform_core/tool_registry.py), calculations and review state. |
| Can I change a customer ID in a prompt? | The session binds the customer and account. Tool arguments cannot select another identity. The allowlisted demo personas need enterprise authentication before any real rollout. |
| What happens with the brief’s ₹50,000 question? | The payment explanation is independent of the currency. Show the rate reset and fee on the card. Voice asks for a USD amount. The service makes no exchange-rate assumption and retires old terms before accepting a correction. |
| What prevents a double submission? | Approvals bind to a proposal revision and signed terms. The [request ledger](../backend/app/mock_enterprise/db.py) scopes an idempotency key by tenant, customer and operation. A matching retry returns the receipt. Changed terms are rejected. |
| Does speech always match the card? | The server calculates the card and passes verified terms to the model. The tests check card amounts, strategy, savings, audio and grounding warnings. They cannot certify every spoken word. |
| Is the code real MFA? | The same-screen code simulates step-up. Real servicing needs independent verification. Keep codes out of speech and transcripts. |
| Is the platform fully declarative? | The manifests select approved handlers, dependencies and policies. A new calculation needs Python and tests. An additional product also needs identity, account and interface support. |
| What did you measure at load? | [Guided text](PERFORMANCE.md) reached a 968.34 ms total p95 at 50 concurrent sessions. That result excludes model inference. [The scaling drill](INTERVIEW.md#5-size-1000-conversations) covers media bandwidth and shared state. |

For an unexpected requirement, clarify the customer, the exact boundary and what happens to existing approvals. Then use the closest [live-edit drill](INTERVIEW.md).
