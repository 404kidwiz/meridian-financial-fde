# Meridian Financial · December 16, 2026

**Handoff on hold.** The [December 16 audit](docs/ANTIGRAVITY-AUDIT.md) scored the deployed preview 68/100. The loan median missed by 11.5 ms and four card voice lookups lacked transaction evidence. Follow-up fixes are local.

[Open the customer preview](https://meridian-demo-k3trjsynja-uw.a.run.app/) · [Production readiness](docs/PRODUCTION-READINESS.md) · [Reviewer guide](README.md) · [Local presenter script](docs/PANEL.md) · [Final QA](docs/FINAL-QA.md) · [Antigravity audit](docs/ANTIGRAVITY-AUDIT.md)

Start with **Compare loan options** on Marcus’s Loans screen. Compare $5,000 with $2,000 by button or voice. The smaller prepayment projects three months and $404.40 saved. Confirmation and verification are on screen. Only synthetic tickets are created. Explore [six sample customers and seven card transactions](README.md#try-the-boundary-cases) for exceptions.

- **Voice.** Use **Check audio** before calling. The mic test stays on the device. Speak when **Listening** appears. The optional welcome may be skipped. To speak over replies, use headphones and enable **Interrupt by voice**. The [voice notes](docs/LIVE.md) explain what we could reproduce with synthetic audio.
- **Live voice.** QA verified 50/50 synthetic loan voice turns. Median first audio was 1,211.5 ms and p95 was 1,953 ms. The loan sample missed at least one first-audio target. Separate checks verified 6/10 card voice lookups and 5/5 free-form text requests. Card first audio had a median of 1,800 ms and a p95 of 3,952 ms. [QA evidence](docs/FINAL-QA.md) measures to the first non-silent packet and excludes device playback.
- **QA.** All 477 backend tests including Chrome, 118 frontend tests and 32 browser tests passed. The browser suite passed on development and packaged builds. Both builds passed four smoke flows. The [Guided benchmark](docs/PERFORMANCE.md) passed 260 requests with p95 of 938 ms at 50 sessions.
- **Preview.** Cloud Run revision `meridian-demo-voice-5f647786c7b8` receives all traffic in `us-west1`. The demo disables operator access and applies [usage limits](docs/DEPLOY_GCP.md). Use the local build for Engineering, reset and [live change drills](docs/INTERVIEW.md). The [standalone tour](mockups/Meridian-review.html) needs no provider.
