# What runs when a customer speaks

A customer can ask a question by voice, change an amount by text and approve the result on screen. Each channel uses the same session and the same Python tools. The provider can propose a lookup. Only authenticated UI endpoints can authorize a service operation.

```mermaid
flowchart TD
    UI[React workspace]
    UI -->|POST + SSE| Text[Guided parser / OpenRouter tool selection]
    UI <-->|PCM + control frames| Voice[Gemini Live gateway]
    Voice <-->|Server credentials| G[Gemini Live]
    Text --> Orchestrator
    Voice --> Orchestrator
    Packs[Loan and card YAML packs] --> Registry[Tool schemas and dispatch]
    Orchestrator <--> Session[Bounded session state]
    Orchestrator --> Registry
    Registry --> Connectors[Parallel HTTP reads]
    Connectors --> CRM[CRM]
    Connectors --> Core[Loan and card core]
    Connectors --> Ledger[ACH ledger]
    Connectors --> Rules[Policy service]
    Connectors --> Ops[Service operations]
    Registry --> Finance[Verified evidence and Decimal schedules]
    Finance --> UI
    Finance -->|Proposal| Guard[ActionGuard]
    UI -->|Confirm and verify| Guard
    Guard -->|Revalidate| Connectors
    Guard -->|Idempotent POST| Ops
    Ops --> DB[(SQLite WAL)]
    DB -->|Receipt and audit| UI
```

## Boundaries that matter

**Ordering.** A one-hour session binds tenant, principal, synthetic customer, account, product and operator status. The process holds up to 2,048 sessions and a 500-turn trace ring. A short lock allocates a generation. Model and HTTP calls run outside that lock. Only the latest generation commits context. A separate proposal revision prevents an approval from drifting to a new amount. A voice interruption invalidates the old generation, cancels pending tools and stops scheduled browser audio. Pending browser events are filtered by generation. A committed ticket survives an interrupted reply.

**Conversation.** OpenRouter streams a function selection. The local parser preserves explicit commands and handles provider failure. Python renders financial text and cards from the same verified results. Gemini uses its own native tool calls and speech. For amount-bearing tools, the server compares currency and amount with the final customer transcript. It asks for USD when a rupee reference is ambiguous. Spoken output can still differ from the tool. A post-check compares transcribed currency and percentage figures with the evidence. Written-out numbers, transcription errors and unsupported statements can escape that check. Use the card as the authoritative record.

**Voice.** Chrome captures with echo cancellation and noise suppression. An AudioWorklet sends 20 ms, mono, signed little-endian PCM16 at 16 kHz. The gateway uses WebRTC voice detection to send explicit start and end events to Gemini. Three consecutive speech frames start a turn, with a 200 ms rolling buffer to preserve the onset. After the detector stops reporting speech, 320 ms of quiet ends the turn. Push-to-talk supplies those boundaries directly. A gap in browser input closes an open utterance after 800 ms. Assistant audio is scheduled at 24 kHz with per-generation tracking. The browser authenticates the first JSON frame. The API retains the Gemini key and recovery handle. The server handles provider interruption independently of tool cancellation. It can attempt a bounded resume or rebuild from compact context. Push-to-talk and the text composer remain available if acoustic conditions are poor. No browser speech synthesis or recorded audio fallback runs.

**Evidence.** Five services run in the same process over real HTTP. Each turn requests the dependencies named by its pack. The client allows up to 320 connections, retains ten idle and permits one jittered retry for transient reads inside a shared 2.5-second budget. A pending event starts after 350 ms. Voice waits another 150 ms before showing a single contextual progress message to avoid a flash on a fast completion. A failed ledger can still yield a verified rate change. Missing policy blocks a financial operation. There is no cross-turn balance cache.

**Money.** Integer cents cross the API. Decimal monthly interest and payments round half up. The final payment clears the remaining principal exactly. The fixture date is December 14, 2026, before the December installment. An immediate extra payment reduces principal before the next modeled period. Rates then stay fixed and the carried fee stays separate. No daily interest is modeled. A payoff eligibility decision gives no binding payoff figure. Elena's example assumes a 36-month term, and the synthetic dispute window is 60 days. Authentication and approval expiry use the real clock.

**Read overlap.** At 200 ms of detector quiet, the gateway can start immutable loan and payment GETs or a card GET. A partial customer transcript can also trigger those reads. The 320 ms endpoint stays separate. Each task belongs to one generation and authenticated account. Only the verified tool can consume its matching data. A failed read, a revision change, age over 2.5 seconds or an active fault preset forces a fresh fetch. Turn completion and cancellation close the tasks. Policies, requests and approval checks always read fresh. The mock ledger is immutable. A mutable upstream would need version validation before reuse. Unused reads can add load, so capacity planning must include up to two additional GETs per active voice turn.

**Intent after interruption.** A single provider tool may execute per reply. The compound payment explanation and comparison remains a single tool. A simple projection cannot inherit a rate explanation just because the model selected the compound tool. After barge-in, the gateway waits for the replacement transcript to finish or stabilize before selecting a matching tool. Late or conflicting tool requests receive an explicit error without dispatch. An explicitly unfinished transcript cannot authorize a lookup. A replacement outside the deterministic parser may need clarification. Financial approval remains on screen.

**Verification and speech.** For read-only projections, an unflagged transcript uses a 150 ms quiet stability guard after both speech end and its last update when the text is grammatically complete with an explicit USD marker (or a settled read-only replacement matching the tool), and falls back to the full 800 ms window for bare-digit or ambiguous phrasing. Amount-bearing actions always keep the full 800 ms post-call window. Explicitly unfinished or interim-only input remains insufficient. Gemini Live is configured with `temperature=0.2` and `max_output_tokens=256`; `thinking_level=MINIMAL` (env `GEMINI_THINKING_LEVEL`) is applied only to Live models that support it, because the default `gemini-3.8-live` rejects a thinking config at setup. The server sends Gemini a compact result with verified terms and relevant pronunciations while retaining full evidence for the browser and grounding checks. When Gemini skips a tool for a recognized payment explanation, next payment, last payment, failure history or payoff question, the controller can withhold that unsupported output, run the read and request a fresh spoken answer. When Gemini returns `turn_complete` with zero PCM frames after a verified tool response, the controller issues one fail-closed in-session readback before falling back to verified text. Neither recovery path can initiate an action.

**Write safety.** ActionGuard signs the selected operation, account and arguments with session identity, policy version, expiry and revision. An action lives for five minutes. Approval above $1,000 starts a two-minute same-screen challenge with three attempts in a rolling five-minute customer budget. The protected form pauses voice transmission. Reissued challenges require fresh approval. The guard revalidates account and policy outside the lock, then reloads the proposal under the lock before claiming it. A shielded submission uses one server key. The service checks the persisted approval and current policy. A single transaction writes the ticket, receipt, audit and any CRM escalation. Duplicate keys are scoped to tenant, customer and operation and checked against a canonical hash. A dropped response triggers status lookup. A process crash before dispatch can leave an unresolved submission. Production needs a durable outbox and reconciler.

**Trust.** Local demo personas are public fixtures. Anyone with access to the demo can request operator mode when enabled. JWTs limit the resulting session. They do not establish a real customer's identity. Logs omit request paths and raw provider failures. Traces use a pseudonym and allowlisted measurements. The authenticated customer view includes its own synthetic account details. The shared policy catalog affects every session. Use only the seeded examples.

## Choices and trade-offs

| Decision | Chosen | Alternative and cost |
| --- | --- | --- |
| Voice | Server-proxied native Gemini Live | Cascaded recognition, LLM and synthesis add hops and more interruption state |
| Answer accuracy | Structured tools with versioned policy rules | Vector retrieval alone cannot reconcile a payment or compute a schedule |
| Arithmetic | Decimal calculations with independent fixtures | Generated arithmetic risks inconsistent cents across channels |
| Integration | HTTP calls to five local services | Direct function calls obscure network budgets and failure modes |
| Text | OpenRouter with a configurable model and constrained function calls | Vendor-specific APIs tie the orchestration to a single provider |
| Packaging | One multi-stage Dockerfile serving built assets and API on the same origin | Separate frontend and API containers require another proxy to preserve SSE and WebSocket behavior |

## Operating risks

| Risk | Likelihood | Impact | Mitigation | Owner |
| --- | --- | --- | --- | --- |
| Live model or SDK change | Medium | High | Locked SDK, configurable model, hosted rehearsal | Voice engineer |
| Provider connection blocked | Medium | High | Verify network and credentials before demo, retain Guided mode | Operator |
| Speaker echo interrupts output | Medium | Medium | Headphones, AEC and push-to-talk | Operator |
| Speech differs from evidence | Low | High | Verified fields, number warning and review screen | Domain engineer |
| Duplicate request | Low | High | Transactional key, receipt reconciliation, race tests | Backend engineer |
| Live session expires | Medium | Medium | Bounded recovery with compact state | Voice engineer |
| Microphone permission denied | Low | High | Visible failure, retry control and persistent text | Frontend engineer |
| Late scope change | Medium | High | Rehearsed policy reload and focused tests | Demo owner |

## Sizing for 1,000 conversations

These are planning estimates. The [local tests](PERFORMANCE.md) reached 50 simultaneous Guided turns.

1. **Workload.** With 1,000 connected sessions and one question every 15 seconds, budget for about 67 turns/s. Three reads per turn imply 200 connector requests/s and around 100 in flight at a 500 ms mean. Retries and bursty arrivals increase the peak.
2. **Media.** Continuous 16-bit mono input is 32 KB/s per stream. At 1,000 streams that is 32 MB/s inbound. Continuous 24 kHz replies would be 48 MB/s outbound on one leg. The upstream leg adds its own traffic and encoding overhead. At 20% simultaneous speech the equivalent active audio is 6.4 and 9.6 MB/s if silence is actually suppressed. Measure open sockets, active talkers and billable audio separately.
3. **State.** Route WebSockets to regional gateways with drain and reconnect support. Store short-lived session and generation state in Redis or equivalent with atomic compare-and-set. Put durable actions, receipts and audit in a transactional database such as PostgreSQL. Authenticate with the enterprise IdP and independent step-up. Enforce per-tenant quotas and redact again at the logging boundary.
4. **Capacity.** Measure active streams per instance, event loop delay, memory, queue depth, token and audio spend, provider quotas and actual onset. Provision headroom against peak simultaneous talkers and provider limits. Use dedicated per-service pools, bulkheads and bounded retries. Protect confirmations and reconciliation before admitting new calls. Offer text when audio quotas are exhausted.
5. **Release.** Load test sustained mixed traffic, exercise region and provider failure, and gate scaling on measured interruption quality, error budget, durable receipt reconciliation and isolation. A single SQLite worker cannot validate those production properties.
