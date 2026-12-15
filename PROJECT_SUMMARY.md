# Meridian Financial · December 14, 2026

[Open the demo](https://meridian-demo-k3trjsynja-uw.a.run.app/) · [Reviewer guide](README.md) · [Eight-minute panel script](docs/PANEL.md) · [Final QA](docs/FINAL-QA.md)

Start with **Start guided demo** on Marcus’s Loans screen. Compare $5,000 with $2,000 by button or voice. The smaller prepayment projects three months and $404.40 saved. Confirmation and verification are on screen. Only synthetic tickets are created.

- **Voice.** Use **Check audio** before calling. The mic test stays on the device. A mixed EMI and rupee question shows the verified bill breakdown and prompts for USD. An unsupported spoken conversion is withheld if its transcript fails the prompt check. The [retest](docs/FINAL-QA.md) includes ten USD corrections and a slow lookup interrupted in 43 ms.
- **Known limits.** All [35 live turns](docs/voice-submission.json) passed automated checks, including the ten standard questions. Across three overlapping calls first audio took 2.84 s at the median and 5.91 s at p95. The 1.2 s target and physical acoustic checks remain open. The earlier ten-minute call passed 28/30 before the changes.
- **Local QA.** 300 Python tests including a Chrome call simulation, 46 frontend tests (including echo-gate coverage), a production build, four keyless API checks and 20 browser tests passed. The [Guided benchmark](docs/benchmark-call-audit.json) completed 260 turns without errors. At 50 sessions total p95 was 946.80 ms and p99 was 997.90 ms.
- **Preview.** Cloud Run revision `meridian-demo-00009-s6x` in `us-west1` receives 100% of traffic (`LATEST`). Operator access is disabled. [Usage limits](docs/DEPLOY_GCP.md) apply. Use the local build for Engineering, reset and [live change drills](docs/INTERVIEW.md). The [standalone tour](mockups/Meridian-review.html) needs no provider.
