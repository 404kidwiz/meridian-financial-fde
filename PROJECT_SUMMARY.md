# Meridian Financial · December 15, 2026

[Open the customer preview](https://meridian-demo-k3trjsynja-uw.a.run.app/) · [Production readiness](docs/PRODUCTION-READINESS.md) · [Reviewer guide](README.md) · [Local presenter script](docs/PANEL.md) · [Final QA](docs/FINAL-QA.md) · [Antigravity audit](docs/ANTIGRAVITY-AUDIT.md)

Start with **Compare loan options** on Marcus’s Loans screen. Compare $5,000 with $2,000 by button or voice. The smaller prepayment projects three months and $404.40 saved. Confirmation and verification are on screen. Only synthetic tickets are created. Explore [six sample customers and seven card transactions](README.md#try-the-boundary-cases) for exceptions.

- **Voice.** Use **Check audio** before calling. The mic test stays on the device. Wait for the English welcome to finish and look for **Listening**. To speak over replies, use headphones and enable **Interrupt by voice**. The [voice notes](docs/LIVE.md) explain what we could reproduce with synthetic audio.
- **Live voice.** QA verified 50/50 synthetic voice turns. Median first audio was 1,122.5 ms and p95 was 1,636 ms. Both first-audio targets passed. [QA evidence](docs/FINAL-QA.md) measures to the first non-silent packet and excludes device playback.
- **QA.** All 442 backend tests including Chrome, 110 frontend tests and 32 browser tests passed. The browser suite passed on development and packaged builds. Both builds passed four smoke flows. The [Guided benchmark](docs/PERFORMANCE.md) passed 260 requests with p95 of 945.68 ms at 50 sessions.
- **Preview.** Cloud Run revision `meridian-demo-voice-d306ecb248f1` receives all traffic in `us-west1`. The demo disables operator access and applies [usage limits](docs/DEPLOY_GCP.md). Use the local build for Engineering, reset and [live change drills](docs/INTERVIEW.md). The [standalone tour](mockups/Meridian-review.html) needs no provider.
