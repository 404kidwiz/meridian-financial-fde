# Meridian Financial · December 15, 2026

[Open the demo](https://meridian-demo-k3trjsynja-uw.a.run.app/) · [Reviewer guide](README.md) · [Eight-minute panel script](docs/PANEL.md) · [Final QA](docs/FINAL-QA.md)

Start with **Start guided demo** on Marcus’s Loans screen. Compare $5,000 with $2,000 by button or voice. The smaller prepayment projects three months and $404.40 saved. Confirmation and verification are on screen. Only synthetic tickets are created.

- **Voice.** Use **Check audio** before calling. The mic test stays on the device. Headphones or push-to-talk are best on a noisy laptop. The [voice notes](docs/LIVE.md) explain what we could reproduce with synthetic audio.
- **Known limits.** Ten synthetic questions passed through live Gemini via the local server. Median first audio was 1.834 seconds and p95 was 5.395 seconds. The 1.2-second target remains open. Room acoustics and device echo cancellation still need a physical check.
- **Local QA.** Application `8b2fc32` passed 301 backend tests including Chrome, 91 frontend tests, the production build, four keyless smoke checks and 21 browser tests. The [Guided benchmark](docs/PERFORMANCE.md) completed 260 turns without errors. At 50 sessions total latency was 968.34 ms at p95 and 1,008.28 ms at p99.
- **Preview.** The Cloud Run demo in `us-west1` disables operator access and applies [usage limits](docs/DEPLOY_GCP.md). Use the local build for Engineering, reset and [live change drills](docs/INTERVIEW.md). The [standalone tour](mockups/Meridian-review.html) needs no provider.
