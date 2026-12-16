# Design

## Revision 5 changes
Adopted the voice-first workspace across all nine views and added a guided path for first-time reviewers.

## Revision 4 changes
Aligned channel states, approval recovery, guided journeys, evidence and financial wording with the revised plan.

## Source of truth

The workspace implements the December 14 design. The nine-state [offline tour](mockups/Meridian-review.html) captures the visual targets. See [the walkthrough](README.md), [architecture](docs/ARCHITECTURE.md) and [measurements](docs/PERFORMANCE.md) for current behavior and limits. Product surfaces include a single customer workspace, sequential review and verification dialogs and an optional engineering inspector.

## Brand
- **Product framing:** A fictional US lender, **Meridian Financial**, runs a servicing assistant built on Blue Machines. The header shows the Meridian wordmark. A small "Powered by Blue Machines" label sits in the workspace footer.
- **Personality:** Calm, exact and accountable. It should feel like a bank statement that can answer questions, not a chatbot toy.
- **Trust signals:**
  - Every dollar figure links to the evidence behind it, such as a calculation, a ledger entry or a policy clause.
  - Projections are labeled as projections.
  - Synthetic data is labeled in a persistent banner.
  - The account number is always masked, for example `•••8412`.
  - Write actions always show a review step and a receipt with a ticket ID.
- **Avoid:**
  - Purple-gradient "AI" styling, sparkles, glowing orbs and animated mascots
  - Chat bubbles for structured numbers (use cards instead)
  - Dark mode as the default, because demos often run on projectors
  - Decorative charts with no decision value
  - Toasts as the only record of a financial action

## Product goals
- **Goals:**
  1. A reviewer can complete journeys L1, L2, L3 and C1 from the plan in under 8 minutes without help.
  2. Text and voice share one visible conversation. Switching channels never asks for the account again.
  3. Every financial answer can be checked on screen in one click.
  4. Slow, failed and interrupted operations are visible and recoverable. They are never silent.
  5. The operator can show latency, failures and the live policy change without leaving the page.
- **Non-goals:** Login and onboarding screens, multi-page navigation, settings pages, historical dashboards and a dark theme.
- **Success signals:** No reviewer asks "where did that number come from?" Barge-in looks instant. Approval never feels ambiguous. **Reset demo** returns the page to a clean state after inline confirmation.

## Personas and jobs
- **Primary personas:**
  - **Marcus Vance**: variable-rate loan holder with a credit card. Default demo persona.
  - **Elena Rostova**: fixed-rate borrower who is inside the seasoning period. Shows a policy restriction.
  - **Priya Shah, Jonah Reed, Nadia Ortiz and Theo Park** cover first billing, an unresolved return, an exhausted waiver and final billing. See the [scenario guide](README.md#try-the-boundary-cases).
  - **Hiring manager**. Follow the default loan journey without credentials or a microphone. See the source of the increase, compare two choices and find the resulting ticket.
  - **Demo operator / evaluator**: Blue Machines engineer driving the demo and opening the engineering drawer.
- **User jobs:**
  - Understand why the payment changed.
  - Compare prepayment options.
  - Investigate failed payments.
  - Check early-payoff eligibility.
  - Request a prepayment.
  - Dispute a card charge and track its status.
  - Ask for a human agent.
- **Operator jobs:**
  - Switch persona and workflow.
  - Inject failure presets.
  - Read the per-turn latency waterfall.
  - Reload the policy after the live edit.
  - Reset the demo.
- **Key contexts of use:**
  - Laptop screen shared over video at 1280–1440px.
  - Headphones by default, laptop speakers with push-to-talk as the fallback.
  - Possibly no API keys, or a failed microphone or network, in which case the guided journey chips carry the demo in text.

## Information architecture
- **Primary navigation:** None. It is a single workspace. The top bar holds:
  - the persona switcher
  - the workflow switcher (**Loans** | **Cards**)
  - two provider chips (text and voice)
  - **Reset demo**
  - the **Engineering** drawer toggle
### Voice-first workspace

Use the approved local payment comparison (tour, screen 2) as the geometry reference. The [reviewer tour](mockups/Meridian-review.html) covers nine static states. If distributing this spec, include the tour at that path or link its packaged equivalent. Tour controls belong only to the preview. The application stays on one page.

```text
Meridian   Customer   Loans / Cards     Text · Voice     Reset demo   Engineering
                         Synthetic demo data · as of Dec 14, 2026

┌────────────────────────────────┬─────────────────────────────────────────────┐
│ VoiceBar                       │ ConversationPane                            │
│ Level bars · state · time      │ Customer question and Meridian response     │
│ Stop · Mute · Push-to-talk · End│ Text input and Send                         │
└────────────────────────────────┴─────────────────────────────────────────────┘
┌───────────────────────┬─────────────────────────┬────────────────────────────┐
│ AccountRail           │ Payment change          │ Prepayment comparison      │
│ Account and activity  │ Rate reset, fee and due │ Strategy totals and Request│
│ Service requests      │ Sources                 │ Sources                    │
└───────────────────────┴─────────────────────────┴────────────────────────────┘
                                                       Powered by Blue Machines
```

Keep the existing component names. `AccountRail` is the lower account card. `VoiceBar` occupies the left half of the top panel. The transcript and composer stay on its right. Only the transcript scrolls inside that panel as turns accumulate. Keep the latest text and input visible, and respect a reader who scrolls back. The lower row renders existing cards by turn ID and generation, with a single source for text and voice. Group a prior scenario with its replacement and retain unrelated evidence. Never move focus on a streaming update.

| Screen | Top panel | Below the conversation |
|---|---|---|
| 01 · Welcome | Start call and a first-name greeting with text input | Account and four guided questions in two columns. Lead with **Explain my payment**. |
| 02 · Why the payment changed | Speaking, timer, Stop and full transcript of this turn | Account, itemized payment change and $5,000 comparison. Both strategy buttons say Request. |
| 03 · Follow-up | Listening after the spoken $2,000 question. The accuracy warning stays beside the answer. | Collapse the old scenario with its superseded label. Keep the payment breakdown and only the new comparison actionable. |
| 04 · Review | Pause audio, replace bars with a crossed mic and make the background inert. | The static sheet shows consecutive steps together. In the product, present one dialog at a time, review then simulated OTP. Never expose the code in the transcript. |
| 05 · Receipt | Listening after the verified ticket read-back | Show the same ticket on the account and receipt. Keep principal unchanged until settlement. |
| 06 · Interruption | Cut-off reply marked Stopped followed by the new question and verified answer | Identify the timed-out service. Separate verified terms from missing payment rows. Offer Retry and Ask for an agent. |
| 07 · Card dispute | Show the previous workflow as read-only and the switch divider. Voice is idle. | Card snapshot, posted charge and dispute proposal with Review and confirm. |
| 08 · Early payoff | Elena’s question, answer and listening controls | Account plus one wide eligibility card. Separate Today and After 6 payments. |
| 09 · Engineering | Keep voice and text together as the operator opens Trace | Compress the partial-result layout beside the drawer. Timings in the preview are illustrative. |

### First-time reviewer path

Start on Marcus and Loans with Engineering closed. Keep the four starting questions visible. **Compare loan options** opens the payment comparison in one click. When voice is configured, show it beside **Start call**. Without Gemini, make the guide the primary button and keep voice availability visible. Request microphone access only on an explicit call start.

The optional [guide](frontend/src/components/DemoGuide.tsx) uses verified results for each step. **Compare $2,000** retires the $5,000 estimate. **Prepare request** opens the normal review flow. Only a confirmed ticket completes the guide. Partial evidence, cancellation and interruptions pause it. Customers can dismiss it without resetting their account. Never automate a confirmation or enter a demo code on their behalf. Keep **Reset demo** available to authorized operators with inline confirmation.

In the static gallery, **Start walkthrough** opens the first screen. Previous, Next, All screens and Finish work offline. Show the screen number and one plain-language cue above the preview. The $2,000 question is a hypothetical. Screen 04 starts a fresh, explicit $5,000 request. Screens 06–09 are separate examples.

## Design principles
1. **Numbers live in cards, words live in the transcript.** The assistant's sentence summarizes. The card carries every figure, its inputs, assumptions and sources. If a spoken or written figure doesn't match the turn's tool results (plan P1.6), the message shows a grounding warning and the card wins.
2. **One conversation, two channels.** Voice turns appear in the same transcript as text turns, with a small mic glyph. Cards that arrive over the voice WebSocket (`calculation`, `pending_action`) use the same components as cards that arrive over text streaming. There is no separate voice screen.
3. **Only current events render.** All streaming text events and WebSocket messages pass through **one client reducer** scoped to the current session and keyed by `turn_id` and `generation`. Discard binary frames after flush until an eligible newer `audio_start`. Ignore events from retired sessions. Apply session-level readiness and connection events without a turn key. Anything with a generation older than the session's current generation is dropped silently, whether it's audio, text, a status line, a card or a proposal.
4. **Show the system working.** While dependencies run, show named status lines ("Checking your payments"), not a generic spinner. Partial answers say exactly what could not be checked.
5. **Nothing is submitted without a visible review.** Proposals are cards with an explicit **Review and confirm** button. A spoken "yes" only opens the review. It never submits.
6. **Interruptions are clean.** On `interrupt_flush`, audio stops, the interrupted reply is cut at the last received transcript chunk and marked "Stopped", and every status line for that turn disappears.
7. **Stream mapping.** SSE `delta` appends to one streaming assistant row. `done` finalizes it. Both `done` and WS `turn_complete` attach trace ID and `grounding_warning` to the same turn. `calculation.kind` selects the evidence type or `ResultCard`, and `missing_fields` marks partial rows. `pending_action` upserts by action ID and opens review only with a matching `review_action_id` or customer click. `status.phase` maps pending, complete and deadline to the named line and reconnecting to the voice bar. `error` shows inline recovery for the turn, updates only a failed provider’s chip or triggers connection recovery. Retry repeats the read, never a write.
8. **Account card and drawer.** On session creation or receipt, load `GET /api/account/snapshot` for the current workflow. Pending, success and failure drive skeleton, loaded and retry states. Select a request row to refresh `GET /api/actions/{id}` and reveal its receipt. Engineering opens Trace for operators. Use `GET /api/telemetry/traces` for spans and audit, `GET /api/telemetry/summary` for policy, and `POST /api/chaos/config` for presets including Normal on Reset faults. Show reload success with the returned clause and version, or an inline validation error.
- **Trade-offs:**
  - Information density over whitespace. This is an operations-grade tool shown to engineers.
  - A light theme only, for projector legibility.
  - One page, which limits deep linking but keeps the demo flow unbroken.

## Visual language

### Color
Light theme tokens. Text pairs are at least 4.5:1. Form-control boundaries are at least 3:1.

| Token | Hex | Use |
|---|---|---|
| `--bg` | `#F7F8FA` | Page background |
| `--surface` | `#FFFFFF` | Cards, panes, dialogs |
| `--surface-muted` | `#F1F3F6` | Account inset, input fills, inactive chips |
| `--border` | `#E2E5EA` | Decorative dividers and card outlines only (not form controls) |
| `--border-strong` | `#8A94A6` | Inputs, OTP digits, chips and toggles (≥3:1 on white) |
| `--text` | `#0F172A` | Primary text |
| `--text-muted` | `#5B6475` | Secondary text and labels |
| `--brand` | `#0B5FFF` | Primary buttons, links, focus ring, active voice |
| `--brand-ink` | `#0A3FA8` | Brand text on a light tint |
| `--brand-tint` | `#E8F0FF` | Selected chip, brand callouts |
| `--success` | `#0F7A4A` on `#E7F6EE` | Settled, requested, eligible |
| `--warning` | `#9A5B00` on `#FFF4E0` | Projection, partial answer, fee, grounding warning |
| `--danger` | `#B42318` on `#FDECEA` | Failed payment, restriction, end call |
| `--synthetic` | `#6B4E00` on `#FFF8DB` | Synthetic data banner |

Status colors always come with an icon and a text label. Color is never the only signal.

### Typography
- **Inter** (`@fontsource/inter`) for UI. Use `font-variant-numeric: tabular-nums` on every amount, date and duration.
- **JetBrains Mono** (`@fontsource/jetbrains-mono`) for IDs such as `SR-2026-…`, `POL-RATE-02` and trace IDs, and for drawer timings.
- **Scale:** 12 / 13 / 14 (body) / 16 / 20 / 28px.
  - The account balance uses 28px semibold.
  - Evidence titles use 16px semibold at the demo width and 14px in compact columns. The speaking state and latest conversation use 16px/24px, reducing to 14px/20px for dense histories.
  - Body text uses 14px with a 20px line height.

### Spacing and layout rhythm
- 4px base unit, using the Tailwind spacing scale only.
- Use 20px card padding at 1440px, 16px gaps across the grid and 12px within cards. Compact cards use 12–16px padding.
- The conversation reading width is capped at 720px.

### Shape, radius and elevation
- **Radius:** 8px for inputs and chips, 12px for cards and dialogs, fully rounded for status chips and the idle mic icon.
- **Elevation:** two levels only.
  - Cards use a 1px `--border` outline with no shadow.
  - Only dialogs use `0 8px 24px rgb(15 23 42 / 0.12)`.

### Motion
- Durations are 120–200ms with ease-out.
- **Allowed:** card entrance (opacity plus a 4px rise), drawer slide, and voice level bars driven by the microphone and playback level.
- **Not used:** shimmer, shake and numbers counting up.
- `prefers-reduced-motion` freezes the level bars and relies on the text label.

### Imagery and iconography
- Lucide icons at 16px in body text and 20px in buttons, with a 1.75px stroke.
- No photos or illustrations, except a single-color empty-state icon.

## Components

All components live under `frontend/src/components/`, with primitives in `components/ui/`: `Button`, `Badge`, `Card`, `Dialog`, `Chip`, `Skeleton` and `Tooltip`. Do not use a UI kit.

Tailwind v4 is CSS-first, so tokens are declared once in an `@theme` block in `frontend/src/styles/tokens.css` (for example `--color-brand: #0B5FFF;`). Do not add a `tailwind.config.ts`.

| Component | Purpose | Variants and states |
|---|---|---|
| `TopBar` | Persona and workflow switch, provider chips, reset, drawer toggle | **Text chip:** `Live` · `Guided` · `Degraded`. **Voice chip:** `Live` · `Unavailable` · `Reconnecting`. A tooltip on each chip gives the reason. Show reset and drawer controls only with the operator flag. Switching and reset follow [Session flows](#session-flows). |
| `SyntheticBanner` | Persistent "Synthetic demo data · as of Dec 14, 2026" | Single state. Cannot be dismissed. |
| `AccountRail` | Lower account card with balance, terms, payment activity and requests | Loading skeleton · loaded · error (retry link). Loans and Cards variants. A new request row animates in once. |
| `ConversationPane` | Shared text and voice transcript plus composer | Empty (greeting above the input and guided questions below) · streaming · waiting on dependencies · partial answer · interrupted · error with retry. |
| `MessageRow` | One turn | **Role:** customer / assistant / system. **Channel glyph:** keyboard / mic. **States:** provisional (italic, muted; from `transcript_partial`) · final (from `transcript_final`) · interrupted (dimmed, "Stopped" tag, cut at the last received chunk) · superseded · `grounding_warning` (warning note "Check the card for exact figures"). Include a system row for session notices. The assistant's voice text comes from output transcription. |
| `SessionDivider` | Marks a workflow switch in the transcript | "Switched to Apex Rewards Visa •••4519" or "Switched to Personal loan •••8412". |
| `StatusLine` | Named dependency progress inside a turn | Appears on pending status at 350ms ("Checking your payments"). Static dot while pending, check mark when done, warning on deadline ("Couldn't reach payments. Showing what I could verify."). Removed on interrupt or a stale generation. |
| `EvidenceCard` | Figures behind an answer. Kinds: `payment_change`, `scenario_comparison`, `failed_payments`, `eligibility`, `transaction_review` | **States:** expanded (inputs, assumptions, policy ID and version, transaction refs, before/after table) · collapsed (headline numbers plus a "Sources" row) · projection badge · partial (missing rows marked "Not verified") · superseded. When a follow-up answer arrives, earlier scenarios for the same question collapse to their headline and get a "Superseded by $2,000.00 scenario" tag. Leave unrelated evidence intact. A Sources control toggles the supporting references and assumptions. The `eligibility` kind has two sections, **Today** and **After 6 payments**, so Elena's current restriction and future fee read separately. |
| `ScenarioComparison` | Prepayment comparison: reduce term vs reduce payment, side by side | Show the baseline and two equal strategy columns with regular payment, payments left, last payment, future interest, interest saved and months saved. For a verified projection each strategy has a Request button sending an explicit turn with amount and strategy. If absent in speech or text, ask which strategy first. Clicking the amount chip opens a small input. Submitting it **sends a normal turn**, "What if $X instead?", so the server updates the session and voice stays in sync. It never recalculates on the client. |
| `ResultCard` | Generic fallback for a journey with no dedicated component (plan P1.1) | Title, key-value rows and a Sources row. Same expanded and collapsed states as `EvidenceCard`. |
| `ActionProposalCard` | Pending write action (`request_prepayment`, `request_dispute`, `escalate_to_agent`) | See the [action states](#action-proposal-states) table. Shows the operation, amount and strategy or transaction (summary only for escalation), masked account and a **Review and confirm** button. |
| `ConfirmDialog` | Explicit approval | Read-back of the action, applicable amount and strategy or transaction, masked account and policy reference. Buttons: **Confirm request** (primary) and **Cancel** (secondary). Cancel declines through `POST /api/actions/{id}/confirm` with `approved: false`. Confirm sends `approved: true`. Both include `session_id` and the proposal revision as `expected_revision`. While open, the client stops sending microphone audio and the voice panel shows `paused_for_verification`. |
| `OtpDialog` | Simulated step-up for amounts of $1,000.01 and above | Six single-digit inputs that accept paste, with `--border-strong` outlines. A separate panel labeled "Demo inbox (simulated SMS)" shows the code. **States:** entering · verifying · wrong code (attempts left) · expired · locked. Submit `session_id`, `expected_revision`, `challenge_id` and `otp_code` to `POST /api/actions/{id}/verify`. Keep the code confined to the simulated inbox and input. On expiry or lock show **Start again** (410). Request a fresh proposal through a normal turn, retain attempt limits and require new confirmation. Never reset the card locally. If status polling finds `awaiting_otp` without a local challenge, repeat the same authenticated confirmation to recover it once. Cancel uses the same decline path as review. |
| `ReceiptCard` | Durable outcome | Ticket ID in mono with a copy button, a "Requested" status pill, a timestamp, and the note "Principal updates after settlement" for prepayment only. For disputes and escalation show the review or follow-up status. A replay shows "Already requested, original receipt". |
| `VoiceBar` | Left side of the upper panel on a flat brand tint | Call timer, level bars, **Stop** while speaking, **Mute**, **Push-to-talk: Off/On** toggle, **End** (danger). **Hold to talk** appears only when push-to-talk is on. States: see the [voice state table](#voice-state-machine). |
| `JourneyChips` | Guided prompts | Four chips in walkthrough order (L1, L2, L3, C1), plus follow-up chips after each answer, such as "What if $2,000 instead?". L1 sends the compound increase and $5,000.00 comparison question. L2 offers last payment and six-month failure history. L3 offers eligibility then options. C1 switches to Cards when needed and asks to review the $489.00 Apex Cloud Digital charge. Offer Dispute this charge as an explicit proposal turn. For loan chips on Cards switch back to Loans first. Hide unavailable journeys for Elena. When the text chip is `Guided`, the chips are the main input path. |
| `EngineeringDrawer` | Operator inspector | Four tabs. **Trace:** a waterfall with real offsets for planning, each backend, calculation, synthesis and first audio, plus retry, deadline and grounding badges. **Failures:** Normal, Slow payments (1,500ms), Payments unavailable, Policy unavailable, and Reset faults. **Policy:** current `POL-PP-01` version and clause, and a **Reload policy** button that calls `POST /api/policies/reload` after the YAML is edited in code. **Audit:** sanitized events. Closed by default. |

### Action proposal states
These are the plan P0.4 lifecycle names. `checking_status` and `replayed` are UI-only display states: `checking_status` covers a lost submission response while the client polls, and `replayed` covers a `requested` receipt whose replay flag is set.

| State | Card appearance | Copy |
|---|---|---|
| `proposed` | Brand outline, **Review and confirm** enabled | "Ready for your review" |
| `confirmed` | Brief transitional state | "Confirmed" |
| `awaiting_otp` | Opens `OtpDialog`; card shows a lock icon | "Verification required for amounts over $1,000.00" |
| `submitting` | Buttons disabled, inline progress | "Submitting…" |
| `checking_status` | Buttons disabled, polling `GET /api/actions/{id}` | "Checking request status…" |
| `requested` | Replaced by `ReceiptCard` | "Requested" |
| `replayed` | `ReceiptCard` with a replay note | "Already requested, original receipt" |
| `failed` | Danger outline, **Try again** requests a fresh proposal only after definitive failure | "We couldn't submit this request" plus the reason |
| `declined` | Muted, collapsed | "You declined this request" |
| `expired` (HTTP 410) | Muted, **Start again** asks for a new proposal | "This review expired" |
| `superseded` (HTTP 409) | Struck through, collapsed | Strategy, account or workflow change: "Review the updated request". Amount change: "Replaced by new amount". Policy change: "Policy updated to v…, review new terms". |

### Voice state machine
Server messages from plan P0.2, browser connection events and the explicit controls below drive transitions. The microphone level only animates the bars; it never changes state. There is no client-side voice-activity detection.

| State | Entered on | Visual | Copy |
|---|---|---|---|
| `idle` | Page load, after **End** | Mic icon and **Start call** in the left voice panel | "Start call" |
| `connecting` | **Start call** clicked | Pill with a static spinner icon | "Connecting to Meridian…" |
| `greeting` | First authenticated `ready` | Spoken welcome, level bars and Skip. Capture stays closed. | "Hi, I’m Meridian. How can I help?" |
| `listening` | After the greeting or a completed reply, once playback and its echo tail finish | Brand pill, microphone level bars | "Listening" |
| `user_speaking` | First `transcript_partial` with role customer | Brighter bars, provisional customer row in the pane | "Go ahead" |
| `thinking` | `transcript_final` with role customer; or a text turn sent during a call | Static dot; `StatusLine` names a dependency after 350ms | "Checking your payments" |
| `speaking` | `audio_start` with the current generation | Playback level bars and a Stop button | "Speaking · mic paused" by default, "Speaking · talk to interrupt" when enabled |
| `interrupted` | `interrupt_flush` | `--warning` border for 120ms | "Stopped" |
| `muted` | **Mute** pressed (client stops sending microphone audio) | Muted pill, crossed mic icon | "Muted" |
| `paused_for_verification` | `ConfirmDialog` or `OtpDialog` opens | Crossed mic and timer with level bars removed | "Voice paused for verification" |
| `reconnecting` | Unexpected socket close or `status.phase` = `reconnecting` on upstream `goAway` or a stalled answer | Warning pill | "Reconnecting, your conversation is saved" |
| `unavailable` | Connection failure, denied mic, unsupported device or no Gemini key | Muted pill plus reason | "Voice unavailable, keep typing" |

**Level display.** While listening, meter the active microphone. While speaking, use the output being played. Never derive a barge-in from bar height. Clear queued output and freeze the display immediately on interruption. Suppress mic metering while muted, while push-to-talk is released in manual mode and during verification. A disconnected or waiting session cannot show simulated live levels. Reduced motion keeps static bars and a textual state. Recover only the current connection. An old timer or ended source cannot switch a new call to Listening.

**Exits:**
- `interrupted` → `user_speaking` on the next customer `transcript_partial`. → `thinking` if a text turn caused the flush. → `listening` after **Stop** (`interrupt`) or push-to-talk release while waiting for input. **End** (`stop`) always closes intentionally and returns to `idle` without reconnecting. A text-only turn that finishes during a call returns to `listening` on `done` and empty playback.
- `paused_for_verification` → `listening` only after the last dialog closes on an active, connected, unmuted call. Keep capture paused between review and OTP. Preserve mute and push-to-talk preferences through dialogs and reconnect. Ignore Space while dialogs are open. Only after a successful request, a fresh `audio_start` reads back the verified ticket once.
- `muted` → current underlying call state on unmute. Mute gates input independently of playback and overrides Hold to talk.
- `reconnecting` returns to the current call mode only on authenticated `ready`. Preserve mute, manual capture and verification pause. Use the bounded recovery in plan P0.2. Failed recovery or a text-only answer after the audio timeout shows `unavailable` with the reason and keeps the last verified answer.
- **Push-to-talk:**
  - Off by default. The mic opens automatically between replies. **Interrupt by voice** enables full duplex with echo detection for headphones. Keep it off on speakers.
  - Show a single [lookup message](docs/screenshots/voice-checking.png) if a dependency is still pending about 500 ms after the lookup began. Clear it on completion, interruption, text entry, reconnection or reply audio.
  - Offer **Wait tone** only in push-to-talk mode. The opt-in cue lasts 90 ms and requires closed capture. It never counts as response audio.
  - When on, the client sends audio only while **Hold to talk** is pressed, or while Space is held with focus outside editable fields, buttons and dialogs, with the microphone unmuted and verification closed.
  - It sends `push_to_talk` start and stop controls.

### Session flows
- **Persona switch:**
  - If a call is active or a proposal is open, confirm first: "Switching customer ends the call and clears this conversation."
  - Then end the call, close the WebSocket, call `POST /api/auth/session` with the previous token to replace the session for the new persona, clear the transcript, account card and drawer, and show the empty state. Prompt Marcus customers with all four chips and Elena with early payoff only.
- **Workflow switch (Loans ↔ Cards):**
  - The customer stays the same. The client calls `POST /api/auth/session` with the previous token, same persona and the new workflow, and any active call ends.
  - Earlier messages stay visible but read-only above a `SessionDivider`. Open proposals from the previous workflow become `superseded` on the server and in the UI. Discard late prior-session updates. Keep submitted requests intact.
  - The account card switches to the new account. **Start call** begins a new voice session in the new workflow.
- **Reset demo:**
  - Confirm inline.
  - Call the operator reset endpoint `POST /api/demo/reset` (plan P1.8). End the call, close the socket, re-authenticate the default persona (Marcus, Loans), clear the transcript, rail, drawer and failure presets, and show the empty state.

## Accessibility
- **Target standard:** WCAG 2.2 AA.
- **Keyboard and focus behavior:**
  - Tab order is top bar → voice controls → transcript → composer → account → evidence and actions → drawer.
  - The focus ring is 2px `--brand` with a 2px offset.
  - Dialogs trap focus and return it to the triggering card.
- **Shortcuts:**
  - `Enter` sends and `Shift+Enter` adds a new line.
  - Holding `Space` while focus is outside editable fields, buttons and dialogs is push-to-talk, and only works when push-to-talk is on.
  - `Esc` dismisses dialogs without submission. Reopen a pending OTP with **Continue verification** on the card. Dismissal never cancels a submitted request.
  - There is no global call shortcut; the **Start call** button is focusable. Avoid ⌘/Ctrl+Space (Spotlight and input-source switching) and Ctrl/⌘+Shift+V (paste as plain text).
  - All actions, including approval and OTP, work with the keyboard only.
- **Contrast and readability:**
  - Text tokens meet 4.5:1.
  - Form controls use `--border-strong` against white (3.06:1). Against page, muted or tinted surfaces use `--text-muted` for control boundaries. Use `--brand-ink` for text on `--brand-tint`.
  - The minimum text size is 12px, used for labels only.
- **Screen-reader semantics:**
  - The transcript is `role="log"` with `aria-live="polite"`. Only final turns are announced.
  - A visually hidden `aria-live="polite"` region announces only these voice events: call connected, paused for verification, reconnecting, unavailable and call ended.
  - Errors and OTP failures use `role="alert"`.
  - Evidence cards use real `<table>` elements with captions.
  - Icon-only buttons have an `aria-label`.
- **Reduced motion and sensory considerations:**
  - Level bars freeze under reduced motion.
  - Before **Start call**, only **Check audio → Play test tone** can play a sound. No sound or microphone permission prompt starts automatically.
  - Offer **Check audio** as a secondary control when live voice is available. The dialog includes a local level meter, **Test mic** and a close button. Escape closes the dialog, stops capture and returns focus. The check stops after eight seconds.
  - The transcript works as always-on captions during voice.

## Responsive behavior
- **1440 × 900 reference.** Use a 68px header and 36px synthetic banner. Center the workspace up to 1600px with 24px side padding and a 20px top gap. Split the upper panel 46/54 between call and conversation. A 104px playback meter sits above state, timer and controls. Allow the panel to grow for an interruption or a switch divider.
- **Evidence grid.** Divide available width after gaps in proportions 26/30/44 for account, explanation and choice. A single result, receipt or question grid spans the two right columns. Keep footers and sources aligned. Anchor attribution at the lower right.
- **Short laptop screens.** At 1280 × 720 keep controls legible and let the page scroll vertically to results. Provide keyboard access to the latest evidence and composer in document order. Never obscure an active request behind the operator view.
- **Drawer.** Dock 400px at the right at 1400px and above, 352px at 1280–1399px. Below 1280px use a dismissible 400px overlay with independent scroll, focus containment and focus return to Engineering. The underlying page remains in place.
- **1024–1279px.** Reduce gaps, padding and meter bar widths. Wrap labels and controls before truncating values. Keep both strategies side by side without horizontal page scroll. Below 1024px put the current result above the account history. At 740px and below, stack the call controls, conversation and questions. Keep the comparison table and verification form within the viewport down to 320px.

- **Touch and hover differences:** Tooltips also open on keyboard focus. **Hold to talk** supports pointer down and up.

## Interaction states
- **Loading:**
  - Skeletons for account sections and card bodies.
  - Named `StatusLine`s for dependency work, never a page-level spinner.
  - The first useful text or card replaces ordinary pending progress. Retain a deadline warning beside a partial result until retry.
- **Empty:**
  - The conversation shows a greeting with the customer's first name and the four journey chips for Marcus or four account-specific loan shortcuts for customers without cards.
  - The request list in the account card says "No open requests".
- **Error:**
  - Inline in the turn: what failed, what was still verified, and two buttons, **Retry** and **Ask for an agent**. **Ask for an agent** sends a turn that proposes `escalate_to_agent`.
  - A provider failure switches the matching chip to `Degraded` or `Unavailable` without clearing the transcript.
- **Partial:**
  - The card marks missing rows "Not verified", with the reason.
  - Actions that depend on missing policy are disabled, with the reason in a tooltip.
- **Success:**
  - A receipt card appears below the transcript and the request appears in the account card.
  - A toast can echo it, but is never the only record.
- **Disabled:**
  - Outside modal review and verification the composer stays enabled during a call, and a new text turn interrupts speech.
  - Action buttons disable while submitting.
- **Slow network:**
  - At 2.5s from the first dependency dispatch the turn returns verified partial facts.
  - A socket loss shows `reconnecting`.
  - A submission that loses its response shows `checking_status` until it resolves.

## Content voice
- **Tone:** Plain and specific, like a careful servicing agent. Short sentences, numbers first.
- **Terminology:**
  - "Monthly payment", not "EMI". EMI is accepted as input, and the reply shows "(EMI)" once if the customer used it.
  - "Early payoff" for foreclosure.
  - "Requested", not "Done", for a submitted request.
  - "Projection" for simulations.
- **Microcopy rules:**
  - Preserve verbatim customer input. Displayed money elsewhere always shows cents ($795.39). Dates use the style "Jan 1, 2027". Account numbers are masked (`•••8412`).
  - Status lines use the form "Checking your payments", "Checking your loan" and "Checking the policy", with no ellipsis.
  - Never say "guaranteed" or "approved" about a request.
  - For rupee input, ask once: "Your loan is in US dollars. What amount in USD would you like to use?" After explicit USD input show a "USD" chip on the turn.
  - Error copy names the system ("payments") and the next step.
  - No exclamation marks and no emoji.

## Implementation constraints
- **Framework and styling system:**
  - React 19, Vite, TypeScript (strict), Tailwind v4 with an `@theme` block, Lucide, `@fontsource/inter` and `@fontsource/jetbrains-mono`.
  - No UI kit.
- **State:** One `useReducer` store in `frontend/src/state/session.ts` receives streaming text events and WebSocket messages. It holds the current `generation` and drops older events. Components read from it and never mutate it directly.
- **Design-token constraints:** Colors come only from the `@theme` tokens in `styles/tokens.css`. No raw hex in components. Spacing uses the Tailwind scale only.
- **Performance constraints:**
  - Initial JS is at most 250 KB gzip.
  - Audio capture runs in `public/capture-worklet.js`, off the main thread.
  - Streaming text deltas are batched with `requestAnimationFrame`.
- **Compatibility constraints:**
  - Latest Chrome is the primary browser and has full voice support.
  - Safari and Firefox get text and guided chips, plus voice where `AudioWorklet` and `getUserMedia` work.
  - The page must work at a 1280×720 shared-screen size.
- **Test and screenshot expectations:**
  - Four Playwright captures at 1440×900: the empty state, L1 with the scenario card, OTP plus receipt, and an interrupted turn.
  - An `axe` scan with zero serious violations.
  - Manual checks of audio, microphone permission and keyboard-only approval in Chrome.

## References
Mobbin references from web apps. They were used for structure only, not copied.

| Pattern | Reference | What we take |
|---|---|---|
| Account summary and detail | [Monarch Goals](https://mobbin.com/screens/056d10fd-8cd4-412b-85ef-3b1589bf36f8?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp), [Revolut Home detail](https://mobbin.com/screens/078dc5c7-c292-4326-91ac-5f12451333f1?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp), [Copilot Money Accounts](https://mobbin.com/screens/2f744055-89e7-4044-80c5-d097d4d023e5?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | An account summary, right-aligned tabular amounts, a projection disclaimer under figures, and a detail panel with status, statement and fees rows |
| AI assistant with structured results | [Navan AI Assistant](https://mobbin.com/screens/39b5baf9-e66c-4fce-9daf-21681c538d15?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp), [Langdock](https://mobbin.com/screens/8e084e8b-3d61-41f9-8230-104462b21dc2?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | Separate words from structured results and show progress with `StatusLine` |
| Approved voice layout | [PlayAI](https://mobbin.com/screens/3048235f-760d-4ec2-bf7e-b5c264715402?utm_source=chatgpt&utm_medium=ai-assistant&utm_source_platform=mcp), [Telegram](https://mobbin.com/screens/cddafed7-88a6-4122-be08-3959b3629313?utm_source=chatgpt&utm_medium=ai-assistant&utm_source_platform=mcp) | Centered speaking state, elapsed time and grouped controls. Meridian pairs these with a shared transcript above the financial details. |
| Live voice controls | [Hume AI EVI playground](https://mobbin.com/screens/b22319ad-d793-4388-8ee4-16e0da6ba2f7?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp), [Fabric voice note bar](https://mobbin.com/screens/7865a0a4-8161-46b0-b5bf-f772cb6d2024?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp), [ElevenLabs Scribe Realtime](https://mobbin.com/screens/afbeaa5b-278e-4f05-a1c1-6ef96875ee39?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | A call panel with timer, level bars, mute and a red end-call button. Turn-ended markers in the transcript. A right-hand config panel (our drawer). A live transcript beside the controls |
| Step-up verification | [Square verify modal](https://mobbin.com/screens/155d2c32-7007-4c98-81ef-7ae61c72c8f3?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp), [Shopify 6-digit code](https://mobbin.com/screens/c85d5ff1-20be-443e-9f7a-cbe8ae12dfaa?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp), [Airwallex transfer verify](https://mobbin.com/screens/fcef7df2-681c-4be4-a912-97354d1ad91b?utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | A modal over the dimmed action context, six segmented digits, a masked destination, and a transfer summary kept visible behind the dialog |
| Request outcome | [Whop refund requested](https://mobbin.com/flows/5044d298-01fa-43ff-8672-ff51294f12bb?tab=screens&utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp), [Revolut Report fraud](https://mobbin.com/flows/927548ab-ff28-4fc0-84f7-2a0877aec7b9?tab=screens&utm_source=antigravity&utm_medium=ai-assistant&utm_source_platform=mcp) | Transaction selection before reporting, and a clear "requested" outcome with a toast echo |

## Decisions log
- [x] **Workspace C** (2026-12-14). Use the voice-first layout for all nine views. Keep the walkthrough navigation outside the application.
- [x] **Brand** (2026-12-14, Andrew): keep **Meridian Financial** as the fictional lender, with "Powered by Blue Machines" in the workspace footer.
- [x] **Voice fallback** (2026-12-14, Andrew): no recorded backup clip. If the microphone or network fails, the guided journey chips in text are the only fallback. The voice chip shows `Unavailable` with the reason, and the demo continues in text.

## Open questions
None.
