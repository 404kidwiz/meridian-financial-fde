# Eight-minute technical review

Start on Marcus Vance with Engineering closed. Keep the app at desktop width. Use the **local build** (`make dev` or `docker compose up --build`) for the Engineering, Failures, and Trace steps below — the public Cloud Run preview sets `ALLOW_OPERATOR=false` and hides operator controls. For a short hiring-manager visit, select **Compare loan options** and follow the three prompts. The [keyless guide](../README.md) works on a fresh copy without any provider accounts. For the longer panel discussion, see the [five interview drills](INTERVIEW.md).

| Elapsed time | Demonstrate | Evidence |
| --- | --- | --- |
| 0:00–1:15 | Explain my payment. Open Sources. | $6.20 reset, $35 separate ACH fee and $830.39 due. Compare the last installments for both strategies. |
| 1:15–2:15 | Ask “What if $2,000 instead?” by voice if configured, otherwise choose the chip. | The old estimate becomes read-only. The new estimate saves three months and $404.40 with a shorter term. |
| 2:15–3:15 | Set Slow payments. Ask for failed payments and interrupt with “Check my last payment.” | The latest successful payment was $789.19 on November 1. The older turn stays stopped. |
| 3:15–4:15 | Set Payments unavailable and ask why the payment changed. Reset faults and retry. | One retry, a partial answer at the deadline and a recovered explanation. |
| 4:15–5:15 | Request a $2,000 prepayment to reduce term. Review the terms, confirm, type the demo code. | A single service ticket. Principal stays unchanged. |
| 5:15–6:00 | Switch to Elena Rostova. Check early payoff. | Four payments today. The fee applies only after the six-payment restriction ends. |
| 6:00–7:00 | Return to Marcus and dispute the $489 charge. | The same confirmation flow creates a dispute. No code is needed for $489. |
| 7:00–7:30 | Open Engineering and inspect Trace and Audit. | Show real offsets, retries and the ticket event. |
| 7:30–8:00 | Compare the two packs and the [scaling estimate](ARCHITECTURE.md#sizing-for-1000-conversations). | The [benchmark](PERFORMANCE.md) measured 50 concurrent sessions. The 1,000-session case is capacity planning. |

For a requested rule change use the [minimum exercise](../README.md#interview-exercise--increase-the-minimum-to-500). The regression test changes a temporary catalog, exercises $499 and $500 in both products and verifies stale proposals and receipts. A separate rehearsal in a disposable copy added a remaining-installment lookup by changing four files. It returned 25 for Marcus and appeared only in loan tool declarations. The scripted edit and focused test took 4.31 seconds in that copy. This timing excludes writing the script and is not a human live-edit estimate. The extra lookup is deliberately absent from the submitted feature set.
