# Guided servicing performance

**December 16, 2026 · Release `bfbf3a8`.** The [Guided benchmark](benchmark-validation-2026-12-16.json) completed 260 requests across 1, 10 and 50 sessions without errors. The 200 requests at 50 sessions took 541.16 ms at p50, 975.05 ms at p95 and 1,029.64 ms at p99. This local run overlapped browser checks. All four fault checks and three action cases passed. See [live voice measurements](FINAL-QA.md) for real provider calls.

**December 16, 2026 · Release `4dce034`.** The [Guided benchmark](benchmark-recovery-2026-12-16.json) completed 260 requests with zero errors at 1, 10 and 50 concurrent sessions. At 50 sessions, the 200 requests took 559.6 ms at p50, 1,006.7 ms at p95 and 1,052.8 ms at p99. This run overlapped browser tests and a container build. Four fault checks and three action cases passed. See [provider testing](FINAL-QA.md) for the separate live latency samples.

**December 16, 2026 · Release `be21421`.** The [Guided benchmark](benchmark-retest-2026-12-16.json) completed 260 requests with zero errors at 1, 10 and 50 concurrent sessions. At 50 sessions, the 200 requests took 731.6 ms at p50, 1,185.3 ms at p95 and 1,221.3 ms at p99. This run overlapped browser and recognition testing. Four fault checks and three action cases passed. See [provider testing](FINAL-QA.md) for the separate live latency samples.

**December 16, 2026 · Release `988ee6c`.** The [local Guided run](benchmark-2026-12-16.json) completed all 260 requests at one, ten and fifty concurrent sessions with no errors. At 50 sessions, the 200 requests took 537.7 ms at p50, 938 ms at p95 and 1,065.5 ms at p99. Four fault and recovery checks and three action cases passed. A lost receipt returned HTTP 504 while the ticket count stayed at one. The timing excludes provider calls. See [live provider results](FINAL-QA.md) for separate voice and text checks.

**December 15, 2026 · Post-audit build `a94ee8c`.** The [local Guided benchmark](benchmark-neon.json) completed all 260 synthetic text requests without errors at 1, 10 and 50 sessions. At 50 sessions the 200 requests took 507.29 ms at p50, 945.68 ms at p95 and 994.53 ms at p99. All four dependency checks passed. Concurrent approval, verification and lost-receipt recovery each produced one ticket and one audit event. This run excludes model inference. See [live voice measurements](FINAL-QA.md) for the separate Cloud Run sample.

**December 15, 2026 · Gemini latency changes.** The [new Guided run](servicing-gemini-latency.json) passed all 260 requests across 1, 10 and 50 sessions. At 50 sessions, completion took 493.88 ms at p50, 978.62 ms at p95 and 1,021.35 ms at p99. All four fault checks passed. Each of three approval and recovery cases produced one ticket and one audit event. This benchmark uses local text and simulated services. See [voice QA](FINAL-QA.md) for live Gemini latency.

**December 15, 2026 · local voice candidate.** [Guided load and fault checks](servicing-release-qa.json) completed 260/260 turns at 1, 10 and 50 concurrent sessions. At 50 sessions the 200 turns took 454.84 ms at p50, 963.14 ms at p95 and 997.61 ms at p99. All four fault and recovery scenarios passed. Parallel approvals, verification and receipt recovery each produced one ticket and one audit event. The same file includes the separate 20-request live text check. See [release QA](FINAL-QA.md) for the live voice measurements.

**December 15, 2026 · application `8b2fc32`.** The local Guided rerun completed 260/260 text turns with no errors across 1, 10 and 50 sessions. In the 50-session run (200 turns), total p50 / p95 / p99 was 470.27 / 968.34 / 1,008.28 ms. First event p95 was 967.74 ms. Slow and unavailable payment services, recovery, concurrent approval, verification and lost receipts all passed. This uses simulated upstreams. See [final QA](FINAL-QA.md) for separate speech measurements.

**Call repair verification, Dec 14, 2026.** [The local Guided rerun](benchmark-call-audit.json) passed 260 of 260 turns. At 50 concurrent sessions the 200 turns completed in 946.80 ms at p95 and 997.90 ms at p99. No database locks or server errors occurred. The fault scenarios, duplicate approvals, OTP and lost-receipt checks passed. This benchmark exercises local text and simulated backends. For Gemini speech, see [live acceptance](LIVE.md).

**The earlier run passed 260 of 260 Guided turns** on Dec 14, 2026 ([docs/benchmark.json](benchmark.json)). At 50 sessions, total p95 was **972.29 ms** (p99 **1,002.07 ms**) against a 1,500 ms local target, with zero errors, zero SQLite lock warnings, and all fault-recovery and action-race checks green. Prior runs (`951.44 ms` p95 in `benchmark-voice.json` and earlier load failures before the pool fix) remain archived below.

## Previous post-audit measurements (`docs/benchmark.json`)

| Concurrent sessions | Passed | Errors | First useful p50 / p95 (ms) | Total p50 / p95 (ms) | Total p99 (ms) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 20 / 20 | 0 | 343.17 / 826.24 | 343.47 / 826.57 | — |
| 10 | 40 / 40 | 0 | 371.01 / 785.14 | 371.52 / 787.38 | — |
| 50 | 200 / 200 | 0 | 472.26 / 970.92 | 472.61 / 972.29 | 1,002.07 |

Calculator spans at 50 sessions (`n = 100`): p50 `0.02 ms`, p95 `0.18 ms`, p99 `0.22 ms`. Fault recovery: `normal` (`730.38 ms`), `slow_payments` (`1,509.71 ms`), `payments_unavailable` (`2,508.36 ms` partial verified answer), recovery `normal` (`581.35 ms`). Action races: concurrent approval (`431.34 ms`, 1 ticket, 1 audit), OTP (`762.35 ms`, 1 ticket), lost receipt recovery (`610.58 ms`, 1 ticket).

## Prior release measurements (`docs/benchmark-voice.json`)

The [release report](benchmark-voice.json) includes a SHA-256 digest of the shipped application Python and workflow and policy YAML. The benchmark ran on its own local service and database while other tests were running on the same Mac. All three fault and recovery checks and all three approval cases passed. Each approval case produced one ticket and one creation audit record. SQLite lock, destroyed-task, traceback and server error counters were zero.

| Concurrent sessions | Passed | First useful p95 | Total p95 |
| ---: | ---: | ---: | ---: |
| 1 | 20/20 | 829.26 ms | 829.70 ms |
| 10 | 40/40 | 782.77 ms | 783.95 ms |
| 50 | 200/200 | 950.64 ms | 951.44 ms |

At 50 sessions, total p99 was 1,001.49 ms. The [previous build](benchmark-hardened.json) measured 1,005.11 ms total p95. Both runs are local samples and can vary with machine load. These results exclude cloud providers. [Live text and voice results](LIVE.md) use separate clocks and samples.

## First passing Guided run

| Concurrent sessions | Complete / attempted | Errors | First useful p50 / p95 (ms) | Total p50 / p95 (ms) | Total p99 (ms) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 20 / 20 | 0 | 345.64 / 825.41 | 346.47 / 825.85 | — |
| 10 | 40 / 40 | 0 | 375.22 / 780.03 | 375.83 / 780.51 | — |
| 50 | 200 / 200 | 0 | 475.15 / 986.36 | 475.55 / 987.32 | 1,010.94 |

At 50 sessions, the 100 calculator spans had p50 of 0.02 ms and p95 of 0.14 ms against a 10 ms target. Each comparison records a payment recalculation and a projection separately. The run produced no grounding warnings, database lock messages, destroyed-task warnings or server tracebacks. The log check cannot exclude every possible task leak.

## Failure and recovery

The same customer asked the L1 question under each preset. These are single observations. The first normal turn took 728.92 ms, including overlapping policy, loan and payment calls of 27.60, 332.52 and 724.31 ms. Dispatch took 725.76 ms in total.

| Preset | Total (ms) | Retries | Evidence |
| --- | ---: | ---: | --- |
| Normal | 728.92 | 0 | Rate and fee verified |
| Slow payments | 1,514.27 | 0 | Both verified after the delay |
| Payments unavailable | 2,504.87 | 1 | HTTP 503, then deadline. The answer retained the $6.20 rate change and withheld the fee. |
| Normal again | 573.23 | 0 | $35.00 fee verified again |

Each of the following independent synthetic submissions produced one durable ticket and one creation audit event. Replaying confirmation returned the same receipt. The next account snapshot showed the ticket and unchanged principal. There were no unresolved submissions or duplicate commits in these trials.

| Case | Approval to receipt (ms) | Observation |
| --- | ---: | --- |
| Two simultaneous approvals, $500 | 455.47 | Both HTTP 200 responses identified the same ticket |
| Simulated verification, $2,000 | 757.26 | Includes automated entry of the inbox code |
| Lost response, $500 | 593.82 | HTTP 504 after commit, then recovery by action status lookup |

## Reproduce the run

Run `make benchmark` from the repository root. The driver starts one Uvicorn worker on 127.0.0.1 port 8023, uses an isolated temporary SQLite database, sets both provider keys to empty strings, verifies Guided mode and stops the worker on exit. To keep the included evidence, use `cd backend && uv run --frozen python ../scripts/benchmark.py --output /tmp/meridian-run.json`. Add `--port 8024` if the default port is busy.

## Method

The client runs outside the server process. HTTPX sends concurrent authenticated turns over loopback. Each turn uses a new session. The app makes its own loopback HTTP requests to the mock systems. One excluded L1 warm-up is included separately in [the result file](benchmark.json). Twenty sequential turns are followed by four waves of 10 and four of 50. Each group distributes turns evenly across four reads.

| Journey | Question and checked evidence |
| --- | --- |
| L1 | Explain the increase and compare $5,000. Check the fee and projection amount. |
| L2 | Show six months of failed payments. Check both transaction references. |
| L3 | Check Elena’s early payoff eligibility. Verify four credited installments. |
| C1 | Review the $489 charge. Check the card transaction reference. |

Monotonic client timings start just before sending the chat request. First useful time ends at the first evidence card or substantive text delta. Status events do not count. Total time ends after the SSE stream closes. The client checks the final event and the expected evidence. Login, inspector downloads and warm-up are excluded from turn times. Wave wall time in the JSON includes login and trace collection. Trace downloads start after the last turn in each wave finishes. Each trace includes relative offsets for overlapping requests. Adding their durations would overstate customer wait time.

The dependency deadline is 2,500 ms from first dispatch. Profile seed 20261214 supplies separate random streams for each mock. Scheduling can change which session receives a given delay. The normal profile varies latency with random failures disabled. All recorded durations use milliseconds. Percentiles use nearest rank with at least 20 observations for p95 and 100 for p99.

## Earlier load failures

Two [earlier runs](benchmark-before.json) retained up to 100 idle internal HTTP connections. Both completed all turns at 1 and 10 concurrent sessions. The first returned incomplete evidence for 17 of 200 turns at 50 sessions, with total p95 of 2,879 ms. The second moved inspector downloads out of the timed waves and still saw 47 incomplete turns at 50 sessions, with total p95 of 3,713 ms. Both distributions include the failed turns. The file retains every timing, error category and available failure trace.

With the internal client limited to 10 idle connections, four exploratory waves of 50 completed without missing evidence. The measured rerun used that setting, kept the 320-connection maximum and included an additional loan lookup in L2. This is local evidence about the tested configuration. Host load, scheduling and the L2 change limit direct comparisons.

## Scope

The machine was an Apple M1 Pro with 10 logical CPUs and 32 GiB RAM running Darwin 27.2.0 on arm64. The run used Python 3.13.12, FastAPI 0.168.1, Uvicorn 0.57.0, HTTPX 0.29.0 and aiosqlite 0.22.1. The workspace had no Git commit at measurement time. The result file records the UTC start and SHA-256 digest of application Python and workflow and policy YAML files.

These tests measure local Guided text over HTTP and synthetic requests. They do not measure browser rendering, human time to enter an OTP, audible onset, interruption latency, hosted model quality or sustained production throughput. See [live provider checks](LIVE.md) for separate coverage.

## Verification before hosted testing

The [second passing run](benchmark-verification.json) records the application and workflow digest before the hosted adapter changes. All 260 Guided turns passed again. At 50 sessions the first useful p95 was 1,015.19 ms, total p95 was 1,017.13 ms, and total p99 was 1,214.92 ms. The server log counters for database locks, destroyed tasks, tracebacks and errors remained zero. Two simultaneous approvals, simulated verification and recovery after a lost receipt again produced one ticket and one creation audit record apiece. The original passing run and the earlier failures remain above so timing variation is visible.

## Earlier verification with the updated adapters

The [first adapter run](benchmark-release.json) predates voice hardening. It ran in a separate Guided process while the Mac was also exercising the live providers. All 260 turns passed. At 50 concurrent sessions, first useful p95 was 1,074.86 ms, total p95 was 1,079.18 ms and total p99 was 1,342.79 ms. All failure-recovery and duplicate prevention checks passed, with zero server log counters for exceptions, locks or destroyed tasks. [Hosted measurements](LIVE.md) use separate sessions and report the provider results independently.
