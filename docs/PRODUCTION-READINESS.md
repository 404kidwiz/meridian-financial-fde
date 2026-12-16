# Meridian Financial | Production readiness

**Synthetic preview only.** [Regional QA](FINAL-QA.md) verified 50/50 loan voice turns, 10/10 card lookups and 5/5 text requests. One browser lookup took 18 seconds and needed clarification. See the [reliability limits](FINAL-QA.md#connection-history) before a walkthrough. Submission remains on hold. [Independent review, 74/100](ANTIGRAVITY-AUDIT.md)

**Decision for reviewers** · Evaluate the customer journey with fictional accounts. Meridian has no connection to a bank, credit bureau or payment network. A submitted request creates a simulated servicing ticket. The balance stays unchanged.

[Open the customer preview](https://meridian-demo-k3trjsynja-uw.a.run.app/) · [Release evidence](FINAL-QA.md) · [Architecture](ARCHITECTURE.md)

## Two minutes in the customer’s seat

1. **Understand the bill.** Open Marcus Vance’s loan. The principal is $18,023.23. In **Activity & requests**, choose **Failed attempts**. Both payments recovered. One return fee remains. Choose **Back to account**.
2. **Compare options.** Choose **Compare loan options**. Open **Sources** to see why the payment rose from $789.19 to $830.39. The rate change added $6.20 and the fee added $35. Compare the $5,000 estimate with **Compare $2,000**. The smaller amount saves an estimated $404.40 and shortens the term by three months.
3. **Stay in control.** Choose **Prepare request**, review the amount and confirm on screen. Enter the six digits shown in the synthetic inbox. Never say a code aloud. Verify and submit, then choose **Done**. Find the receipt under **Activity & requests** and check the principal again.
4. **Try an exception.** Open **Cards** to inspect the $489 Apex Cloud Digital transaction, or switch to Elena Rostova and check early payoff. Her credited payment count changes the answer. A fresh page load starts a separate visit.

For voice, read **About this preview** first. **Check audio** stays on your device. **Start call** can send microphone audio to Gemini. Wait for **Listening** and ask “What if I pay two thousand dollars instead?” Use only fictional details. Text and quick actions remain available if voice is busy.

## Where policy changes the answer

The [six fictional profiles](../README.md#try-the-boundary-cases) include a first bill with no payment history, a failed debit awaiting resolution, a used waiver and a zero-interest final installment. Compare Jonah’s five credited payments with Nadia’s six to see the payoff rule change at the exact threshold.

In Marcus’s card activity, review the $129 and $164 purchases on consecutive dates. The first is exactly 60 days old and eligible. The second is one day beyond the window. Two $27.50 purchases require the customer to identify the merchant. Pending and reversed entries explain the next step and offer no dispute action.

## How a request moves through Meridian

| Layer | Working in the preview | Boundary |
| --- | --- | --- |
| Customer workspace | Browser voice, typed questions, comparison cards, source details, request history and receipts | A profile selector stands in for customer sign-in. A new public visit gets its own server-assigned workspace. |
| Conversation | Gemini handles live speech. OpenRouter can receive filtered text for planning. Eligible voice reads use server recognition and verified account results. | Audio can reach the provider before any transcript filtering. No real customer information belongs here. |
| Decision and approval | Server-side calculations and policy checks shape the answer. The customer confirms on screen. A prepayment also requires a code. | The same-browser inbox demonstrates a step. It provides no independent proof of identity. |
| Servicing | The application records a request and displays its receipt. Retries use the existing action identity. | Seeded records, mock servicing and local SQLite storage are temporary. No settlement, outbound notification or real agent dispatch occurs. |

## What a bank would need before a pilot with real customers

These are proposed responsibilities and release criteria. Each requires evidence from the institution and its integration environment.

| Owner | Required work | Evidence to approve a pilot |
| --- | --- | --- |
| Identity and security | Replace profile selection with bank sign-in, enforce account entitlements on every operation, and verify sensitive actions through an independent channel. | Demonstrate revocation, account isolation, step-up expiry and replay rejection. Resolve security review findings. |
| Lending and servicing | Connect authoritative balances, policy versions, case management and payment status. Keep estimates, requests and posted transactions distinct. | Reconcile balances and receipts against approved fixtures. Retries and delayed acknowledgements must produce one request, including after failover. |
| Privacy, legal and risk | Approve consent, provider contracts, data locations, retention, deletion and human handoff. Define what happens when consent is declined. | Trace audio, text and logs through each processor. Demonstrate deletion, restricted access and a usable non-voice path. |
| Platform and operations | Move state and limits to durable shared services. Add alerts, audit retention, restore procedures and a rollback plan. | Rehearse provider loss, traffic spikes, database restore and rollback. Reconcile in-flight requests and show that none were lost or duplicated. |
| Product and quality | Test with representative speakers, devices, assistive technology, network conditions and simultaneous calls. | Verify answer accuracy and completion, measure time to audible playback, and independently meet both first-audio targets under the agreed load. |

## Operating limits and rollout

The public Cloud Run preview uses one instance at most. Each process permits four simultaneous calls lasting up to 12 minutes each. Per rolling hour, it allows 240 new visits, 2,400 authenticated chat turns, 20 Gemini connection attempts including retries and 120 OpenRouter planning attempts. Each browser visit can use eight of the 20 connection attempts. A one-hour cookie carries that limit across reloads. Clearing cookies or changing browsers can start a separate allowance. Guided requests can skip the planner. A restart resets these limits. Reloading loses access to the previous visit. These settings limit preview use and establish no production capacity.

The [release checks](FINAL-QA.md) measure from the end of synthetic speech to the first non-silent audio packet. The median target is **1,200 ms or less** and the 95th percentile target is **2,000 ms or less**. Connection setup, browser buffering and sound at the listener’s ear require separate measurement.

Start with a bank sandbox and reconcile against its reference records. After the controls above pass, begin a staff-only read-only pilot. Enable request creation for a limited group only after reconciliation and rollback rehearsals pass. Stop writes on an isolation failure, duplicate ticket or unexplained balance mismatch. Preserve the audit trail, route customers to an agent, reconcile pending cases and restore the last verified release before resuming.
