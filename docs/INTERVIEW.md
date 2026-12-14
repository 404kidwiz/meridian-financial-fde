# Five live interview drills

Start by restating the customer rule, its scope and the boundary that must stay safe. Show one failing example, change the smallest owning file, rerun the example and check an unaffected workflow. Use a fresh copy of the source ZIP for edits. The rehearsal tests below work offline after setup and discard their temporary changes.

From the repository root, run the two files together.

```sh
cd backend
uv run --frozen pytest -q tests/test_workflow_extension.py tests/test_interview_drills.py
```

## 1. Raise the minimum prepayment to $500

**Live reload works today.** Prepare a $499 request before the change and leave it unconfirmed. In [policies.yaml](../backend/app/mock_enterprise/policies.yaml), edit only `POL-PP-01`. Set `minimum_cents` to `50000` and bump its version to `'2026-12-14'`. Use **Engineering → Policy → Reload policy**.

The old approval must return 409. A new $499 attempt must show the new minimum, and $500 must reach review. A prior receipt and a pending card dispute must remain valid. [The existing regression](../backend/tests/test_workflow_extension.py) covers those cases and a simulated voice tool call. Restore both catalog fields and reload before the next drill.

## 2. Pause ACH fee waiver reviews

**The current rule offers a one-time review.** The hypothetical change suspends new reviews. It leaves the historical $35 charge and the $830.39 due amount intact.

Change `POL-FEE-04` in the same catalog. Set `waiver_review` to `false`, change the clause to “An insufficient-funds ACH return incurs a {fee} fee. Waiver reviews are paused.” and bump the version. Reload and choose **Check failed payments**. Verify the new citation and unavailable waiver against the two unchanged ledger entries. The reload summary shows the prepayment rule, so inspect the payment evidence itself. A same-version edit must return 422 and leave the prior rule active.

**Watch for a historical mismatch.** The October charge still cites the old rule version. After the reload, **Explain my payment** retains $830.39 due but withholds the fee explanation because the catalog serves only the active version. Restore the original rule and reload. To keep old charges explainable in production, retrieve the exact version stored on each ledger entry and evaluate current waiver eligibility separately. A refund would need its own authorized write.

## 3. Add “How many installments are left?”

**This read is a rehearsal only.** The [pack contract test](../backend/tests/test_interview_drills.py) checks that the manifest rejects an unregistered handler, both providers receive matching declarations and the card workflow cannot call it. For the full implementation in a disposable copy, make four edits.

1. Add a test using [Journey](../backend/tests/test_e2e_journeys.py). Send the exact question above. Require a `result` row with 25 for Marcus, 32 for Elena and no proposal. Run it before editing the app.
2. Add `remaining_installments` to `READS` in [workflow_pack.py](../backend/app/platform_core/workflow_pack.py).
3. Append this item under `journeys` in [personal_loans.yaml](../workflows/personal_loans.yaml).

   ```yaml
   - id: remaining_installments
     handler: remaining_installments
     aliases: ["How many installments are left?"]
     description: Return the number of remaining scheduled loan installments.
     dependencies: [loans]
     presentation: result
   ```

4. Add this branch inside `_dispatch` in [tool_registry.py](../backend/app/platform_core/tool_registry.py), after the existing account check and beside `request_status`. Restart the backend for Python and manifest changes.

   ```python
   if name == "remaining_installments":
       loan = data.get("loans")
       if not loan:
           return unavailable("the loan schedule")
       count = loan["remaining_months"]
       return result(
           f"You have {count} installments left.",
           card("result", "Remaining term", ["Loan schedule"],
                rows=[{"label": "Installments", "value": str(count)}]),
       )
   ```

These fixtures have one scheduled payment per month. For irregular schedules, count unpaid installments from the ledger. In the disposable rehearsal both persona tests failed before the change. Afterward, 22 focused tests passed, including missing schedule, pack validation and policy checks. The original files remain unchanged. A new free-form Guided phrase may also require [guided.py](../backend/app/domains/guided.py).

## 4. Require verification above $750

**The shipped threshold stays above $1,000.** Confirm whether the boundary is inclusive, which products are affected and how to treat outstanding proposals. The exercise assumes strictly greater than $750 for both monetary operations.

In a disposable copy, set `OTP_THRESHOLD = 75_000` in [action_guard.py](../backend/app/platform_core/action_guard.py). Restart with a fresh session. The [drill tests](../backend/tests/test_interview_drills.py) use a temporary override and verify both the preview and the server response. Every request requires confirmation. At $749.99 and $750.00, approval creates one ticket. At $750.01, approval opens the code challenge and creates zero tickets. Keep the code in the protected form. Verify that [Approval.tsx](../frontend/src/components/Approval.tsx) follows `requires_otp` and any explanatory copy agrees with the rule.

For a production rollout, version the rule, recheck it before submission, retire pending proposals with changed terms and preserve completed receipts. This constant applies across products and does not support tenant-specific runtime changes.

## 5. Size 1,000 conversations

**Measured capacity ends at 50 concurrent Guided turns.** First ask how many sessions are speaking at once, how often they ask questions and what latency the customer needs. See [the load evidence](PERFORMANCE.md) and [the architecture discussion](ARCHITECTURE.md#sizing-for-1000-conversations).

- **Demand.** At one turn per 15 seconds per session, 1,000 sessions average about 67 turns/s. Three dependencies yield 200 requests/s. A 500 ms mean implies about 100 in-flight connector requests before bursts and retries.
- **Audio.** Continuous mono PCM16 at 16 kHz in and 24 kHz out means 32 MB/s inbound and 48 MB/s outbound per 1,000 continuously active streams on the browser leg. Budget the provider leg, encoding, TLS and quotas separately.
- **Proposed rollout.** Drain connections during deployment. Move session ownership and generation checks to shared storage, keep tickets and idempotency in a transactional database, and limit traffic per tenant and dependency. Ramp mixed sessions through 50, 100, 250, 500 and 1,000. Measure first audible answer, interruption delay, queue depth, reconnects and duplicate tickets. Stop on duplicate writes or isolation failures. Offer text if voice capacity is exhausted.
