# Meridian Financial · December 16, 2026

**Synthetic preview only.** [Regional QA](docs/FINAL-QA.md) verified 50/50 loan voice turns, 10/10 card lookups and 5/5 text requests. Browser and concurrent call latency varies. [Independent review](docs/ANTIGRAVITY-AUDIT.md) · [Known limits](docs/FINAL-QA.md#connection-history)

[Open the customer preview](https://meridian-demo-k3trjsynja-uw.a.run.app/) · [Production readiness](docs/PRODUCTION-READINESS.md) · [Reviewer guide](README.md) · [Local presenter script](docs/PANEL.md) · [Final QA](docs/FINAL-QA.md) · [Antigravity audit](docs/ANTIGRAVITY-AUDIT.md)

Start with **Compare loan options** on Marcus’s Loans screen. Compare $5,000 with $2,000 by button or voice. The smaller prepayment projects three months and $404.40 saved. Confirmation and verification are on screen. Only synthetic tickets are created. Explore [six sample customers and seven card transactions](README.md#try-the-boundary-cases) for exceptions.

- **Voice.** Use **Check audio** before calling. The mic test stays on the device. Speak when **Listening** appears. The optional welcome may be skipped. To speak over replies, use headphones and enable **Interrupt by voice**. The [voice notes](docs/LIVE.md) explain what we could reproduce with synthetic audio.
- **Live voice.** QA verified 50/50 loan voice turns, 10/10 card lookups and 5/5 text requests. Regional loan first audio measured 942.5 ms at the median and 1,482 ms at p95. Card results were 1,055 and 1,302 ms respectively. The clock stops at the first non-silent packet and excludes speaker playback.
- **QA.** See [the latest checks](docs/FINAL-QA.md) and the [Guided benchmark](docs/PERFORMANCE.md).
- **Preview.** Cloud Run revision `meridian-demo-voice-f4c0f9e5a292` receives all traffic in `us-west1`. The demo disables operator access and applies [usage limits](docs/DEPLOY_GCP.md). Use the local build for Engineering, reset and [live change drills](docs/INTERVIEW.md). The [standalone tour](mockups/Meridian-review.html) needs no provider.
