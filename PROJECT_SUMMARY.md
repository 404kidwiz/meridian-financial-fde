# Meridian Financial · December 14, 2026

[Open the demo](https://meridian-demo-k3trjsynja-uw.a.run.app/) · [Reviewer guide](README.md) · [Eight-minute panel script](docs/PANEL.md) · [Final QA](docs/FINAL-QA.md)

Start with **Start guided demo** on Marcus’s Loans screen. Compare $5,000 with $2,000 by button or voice. The smaller prepayment projects three months and $404.40 saved. Confirmation and verification are on screen. Only synthetic tickets are created.

- **Voice.** A stall after a verified lookup can now recover the spoken answer once without repeating a tool or microphone input. A stalled partial answer is interrupted. [BrowserOS Neo evidence](docs/FINAL-QA.md) covers the original failure, deliberate fault injection, and normal live calls on localhost and the public preview.
- **Known limits.** The final ten-minute call delivered 30 audio responses with 28 strict passes. Two USD clarification checks failed. First non-silent audio had a 2.25 s median and 5.04 s p95. The 1.2 s goal and physical acoustic checks remain open. The [earlier 50-turn run](docs/LIVE.md) is separate.
- **Local QA.** 275 Python tests including a Chrome call simulation, 40 frontend tests, a production build, four keyless API checks and 15 browser journeys passed. The [Guided benchmark](docs/benchmark-call-audit.json) completed 260 turns without errors. At 50 sessions total p95 was 946.80 ms and p99 was 997.90 ms.
- **Preview.** Cloud Run revision `meridian-demo-00006-kit` in `us-west1` received all traffic. Operator access is disabled. [Usage limits](docs/DEPLOY_GCP.md) apply. Use the local build for Engineering, reset and [live change drills](docs/INTERVIEW.md). The [standalone tour](mockups/Meridian-review.html) needs no provider.
