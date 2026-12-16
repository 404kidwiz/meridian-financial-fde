# Meridian Financial · December 16, 2026

**Synthetic preview only.** [Regional QA](docs/FINAL-QA.md) verified 50/50 loan voice turns, 10/10 card lookups and 5/5 text requests. One browser lookup took 18 seconds and needed clarification. See the [reliability limits](docs/FINAL-QA.md#connection-history) before a walkthrough. Submission remains on hold. [Independent review, 74/100](docs/ANTIGRAVITY-AUDIT.md)

[Open the customer preview](https://meridian-demo-k3trjsynja-uw.a.run.app/) · [Production readiness](docs/PRODUCTION-READINESS.md) · [Reviewer guide](README.md) · [Local presenter script](docs/PANEL.md) · [Final QA](docs/FINAL-QA.md) · [Antigravity audit](docs/ANTIGRAVITY-AUDIT.md)

Start with **Compare loan options** on Marcus’s Loans screen. Compare $5,000 with $2,000 by button or voice. The smaller prepayment projects three months and $404.40 saved. Confirmation and verification are on screen. Only synthetic tickets are created. Explore [six sample customers and seven card transactions](README.md#try-the-boundary-cases) for exceptions.

- **Voice.** Use **Check audio** before calling. The mic test stays on the device. Speak when **Listening** appears. The optional welcome may be skipped. To speak over replies, use headphones and enable **Interrupt by voice**. The [voice notes](docs/LIVE.md) explain what we could reproduce with synthetic audio.
- **Live voice.** In the same region as Cloud Run, QA verified 50/50 loan voice turns. Median first audio was 975 ms and p95 was 1,576 ms. Both loan latency targets passed. In the regional test, card first audio was 1,118 ms at the median and 3,903 ms at p95. Timing ends at the first non-silent packet and excludes device playback.
- **QA.** All 539 backend tests including Chrome, 118 frontend tests and 35 browser journeys passed. Development and Docker each passed the browser suite and four smoke flows. The [Guided benchmark](docs/PERFORMANCE.md) completed 260 requests with no errors. At 50 sessions p95 was 975.05 ms.
- **Preview.** Cloud Run revision `meridian-demo-voice-9be721b237ad` receives all traffic in `us-west1`. The demo disables operator access and applies [usage limits](docs/DEPLOY_GCP.md). Use the local build for Engineering, reset and [live change drills](docs/INTERVIEW.md). The [standalone tour](mockups/Meridian-review.html) needs no provider.
