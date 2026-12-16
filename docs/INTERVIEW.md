# Five live interview drills

After the [eight-minute panel demo](PANEL.md), restate the customer rule, its scope and the boundary that must stay safe. Show one failing example, change the smallest owning file, rerun the example and check an unaffected workflow. The time boxes below are practice targets. Pick one drill for the live change.

Use a fresh, disposable local copy for each drill. Leave provider keys unset. For the first two drills run the local app with operator tools enabled. Start a second terminal at the repository root. All later commands assume you are in `backend/`. Verify the original baseline **before** editing. The seven tests below apply their own temporary changes and need the shipped rules.

```sh
cd backend
uv run --frozen pytest -q tests/test_workflow_extension.py tests/test_interview_drills.py
```

## 1. Raise the minimum prepayment to $500

**3 minutes** · Rehearse with `uv run --frozen pytest -q tests/test_workflow_extension.py`.

**Live reload works today.** Prepare a $499 request before the change and leave it unconfirmed. In [policies.yaml](../backend/app/mock_enterprise/policies.yaml), edit only `POL-PP-01`. Set `minimum_cents` to `50000` and bump its version to `'2026-12-14'`. Use **Engineering → Policy → Reload policy**.

The old approval must return 409. A new $499 attempt must show the new minimum, and $500 must reach review. A prior receipt and a pending card dispute must remain valid. [The existing regression](../backend/tests/test_workflow_extension.py) covers those cases and a simulated voice tool call. Restore both catalog fields and reload before the next drill.

## 2. Pause ACH fee waiver reviews

**5 minutes** · Rehearse with `uv run --frozen pytest -q tests/test_interview_drills.py::test_pause_waiver_review_preserves_ledger`.

**The current rule offers a one-time review.** The hypothetical change suspends new reviews. It leaves the historical $35 charge and the $830.39 due amount intact.

Change `POL-FEE-04` in the same catalog. Set `waiver_review` to `false` and change the clause to “An insufficient-funds ACH return incurs a {fee} fee. Waiver reviews are paused.” A same-version reload must return 422 and leave the prior rule active. Set the version to `'2026-12-14-pause'`, reload and choose **Check failed payments**. Verify the new citation and unavailable waiver against the two unchanged ledger entries. The reload summary shows the prepayment rule, so inspect the payment evidence itself.

**Watch for a historical mismatch.** The October charge still cites the old rule version. After the reload, **Explain my payment** retains $830.39 due but withholds the fee explanation because the catalog serves only the active version. Restore the original rule and reload. To keep old charges explainable in production, retrieve the exact version stored on each ledger entry and evaluate current waiver eligibility separately. A refund would need its own authorized write.

## 3. Add “How many installments are left?”

**10 minutes** · This read is a rehearsal only. The [pack contract test](../backend/tests/test_interview_drills.py) checks that the manifest rejects an unregistered handler, both providers receive matching declarations and the card workflow cannot call it. To exercise actual dispatch, make four edits.

1. Create `tests/test_remaining.py` using [Journey](../backend/tests/test_e2e_journeys.py). Run `uv run --frozen pytest -q tests/test_remaining.py` before editing the app.

   ```python
   import pytest
   from test_e2e_journeys import Journey
   from app.mock_enterprise import seed

   @pytest.mark.parametrize("customer,count", [(seed.MARCUS, "25"), (seed.ELENA, "32")])
   async def test_remaining(client, customer, count):
       flow = await Journey(client).login(customer)
       events = await flow.turn("How many installments are left?")
       assert events["result"]["rows"] == [{"label": "Installments", "value": count}]
       assert "pending_action" not in events

   async def test_missing_schedule(client, monkeypatch):
       from app.platform_core import connector_runtime
       async def unavailable(*_):
           return None
       monkeypatch.setattr(connector_runtime, "fetch", unavailable)
       flow = await Journey(client).login()
       events = await flow.turn("How many installments are left?")
       assert events["result"]["missing_fields"] == ["the loan schedule"]
       assert "pending_action" not in events

   async def test_cards_do_not_get_loan_schedule(client):
       flow = await Journey(client).login(workflow="credit_cards")
       events = await flow.turn("How many installments are left?")
       assert "pending_action" not in events
       assert "Installments" not in str(events)
   ```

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

4. Add this branch inside `_journey` in [tool_registry.py](../backend/app/platform_core/tool_registry.py), immediately before `if name == "request_status":` at the same indentation. Restart the backend for Python and manifest changes.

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

```sh
uv run --frozen pytest -q tests/test_remaining.py tests/test_pack.py \
  tests/test_interview_drills.py tests/test_workflow_extension.py
```

In the disposable rehearsal both customer checks and the missing-schedule case failed before the change. The card isolation check passed. Afterward all 24 focused tests passed. These fixtures have one scheduled payment per month. For irregular schedules, count unpaid installments from the ledger. A new free-form Guided phrase may also require [guided.py](../backend/app/domains/guided.py).

## 4. Require verification above $750

**5 minutes** · The shipped rule triggers above $1,000. Confirm whether the boundary is inclusive, which products are affected and how to treat outstanding proposals. The exercise assumes strictly greater than $750 for both monetary operations.

The [existing drill](../backend/tests/test_interview_drills.py) overrides the threshold and already passes. Copy its `test_lower_otp_threshold` function and parameter decorator to `tests/test_live_otp.py`, keeping imports for `pytest`, `Journey` and `chaos`. Remove only the line that overrides `action_guard.OTP_THRESHOLD`. Run the test. The $750.01 case should fail.

```sh
uv run --frozen pytest -q tests/test_live_otp.py
```

Set `OTP_THRESHOLD = 75_000` in [action_guard.py](../backend/app/platform_core/action_guard.py). Restart with a fresh session and rerun with two control cases.

```sh
uv run --frozen pytest -q tests/test_live_otp.py \
  tests/test_e2e_journeys.py::test_card_switch_review_dispute_status \
  tests/test_e2e_journeys.py::test_explain_compare_and_submit_once
```

All five checks passed in the disposable copy. Every request needs confirmation. At $749.99 and $750.00, approval creates one ticket. At $750.01, approval opens the code challenge and creates zero tickets. The $489 card dispute and $2,000 loan request retain their original behavior. Keep the code in the protected form. Verify that [Approval.tsx](../frontend/src/components/Approval.tsx) follows `requires_otp` and any explanatory copy agrees with the rule. A permanent change would also need to update the [tests pinned to $1,000](../backend/tests/test_action_guard.py).

For a production rollout, version the rule, recheck it before submission, retire pending proposals with changed terms and preserve completed receipts. This constant applies across products and does not support tenant-specific runtime changes.

## 5. Size 1,000 conversations

**5 minutes** · First ask how many sessions are speaking at once, how often they ask questions and what latency the customer needs. Open [the load evidence](PERFORMANCE.md) and [the architecture discussion](ARCHITECTURE.md#sizing-for-1000-conversations). Reproduce the baseline from the saved data offline.

```sh
uv run --frozen python - <<'PY'
import json
from pathlib import Path
for run in json.loads(Path("../docs/benchmark-validation-2026-12-16.json").read_text())["load"]:
    print(run["concurrency"], run["completed"], run["errors"], run["total_ms"]["p95"])
PY
uv run --frozen python ../scripts/voice_trials.py --report ../docs/voice-cloud-run-advisory-2026-12-16.jsonl
```

Guided completed 260 turns across 1, 10 and 50 concurrent sessions with zero errors. At 50 sessions the total p95 was 975.05 ms. The second command grades five sequential calls from the same region as Cloud Run, each with ten planned turns. Regional loan first audio measured 942.5 ms at the median and 1,482 ms at p95. Card results were 1,055 and 1,302 ms respectively. The command exits with status 1 if any target is missed. These samples do not measure 1,000 simultaneous calls.

- **Demand.** At one turn per 15 seconds per session, 1,000 sessions average about 67 turns/s. Three dependencies yield 200 requests/s. A 500 ms mean implies about 100 in-flight connector requests before bursts and retries.
- **Audio.** Continuous mono PCM16 at 16 kHz in and 24 kHz out means 32 MB/s inbound and 48 MB/s outbound per 1,000 continuously active streams on the browser leg. Budget the provider leg, encoding, TLS and quotas separately.
- **Proposed rollout.** Drain connections during deployment. Move session ownership and generation checks to shared storage, keep tickets and idempotency in a transactional database, and limit traffic per tenant and dependency. Ramp mixed sessions through 50, 100, 250, 500 and 1,000. Measure first audible answer, interruption delay, queue depth, reconnects and duplicate tickets. Stop on duplicate writes or isolation failures. Offer text if voice capacity is exhausted.
