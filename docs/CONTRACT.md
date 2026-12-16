# Service contracts

## Browser API

All JSON paths below are same-origin. The demo issuer accepts an allowlisted customer and workflow. Supply its bearer token on subsequent requests. Use the old token when changing selection to retire the prior session. Do not send model credentials to the browser.

Public previews assign an independent server-generated tenant per visit. The current bearer token carries that scope across customer and product switches. A fresh unauthenticated start gets a new scope. With preview limits enabled, login sets `__Secure-meridian-voice` for one hour with Secure, HttpOnly and SameSite=Strict, scoped to `/api/auth/session`. The random marker can only select an existing voice allowance in this process. It grants no access to a previous visit. An unrecognized marker is replaced. Each customer has three incorrect code attempts per rolling five-minute window within a visit. A locked verification returns HTTP 410 with reason **locked** and the remaining wait in **retry_after_seconds**. The client waits before enabling **Start again**. The server enforces the limit.


| Method and path | Input and output |
| --- | --- |
| POST /api/auth/session | customer_id, workflow_id, operator. Returns token, session_id, active_account_id, customer summary, synthetic profiles (id, name, has_card), scopes, revision and independent text and voice capabilities |
| GET /api/workflows | Permitted workflow names and IDs |
| GET /api/account/snapshot?workflow_id=… | Current account, servicing, CRM and loan payment records |
| GET /api/sessions/{id} | Scoped generation, revision, scenario and safe proposal |
| POST /api/chat/turn | session_id, workflow_id, client_turn_id, message. Fetch the SSE response incrementally |
| POST /api/actions/{id}/confirm | session_id, expected_revision and approved. A challenge response includes challenge_id, demo_code, challenge_expires_at and attempts_remaining. Keep it out of telemetry and the transcript |
| POST /api/actions/{id}/verify | session_id, expected_revision, challenge_id and otp_code. Only the protected form sends this |
| GET /api/actions/{id} | State and safe receipt. Poll after uncertain submission. Stale actions return 409, expired ones 410 |
| GET /api/health | Public status only |

The SSE data line contains one JSON object with type, turn_id, generation and seq. A status gives dependency and phase. A calculation has a kind, verified fields, sources and optional missing_fields and reason. A delta carries text. A pending_action carries signed terms in a safe projection, including action_id, revision and any amount, strategy and account suffix. An optional review_action_id opens review. A done event includes trace_id, revision, text_mode, pending_action_id and grounding_warning. An error identifies scope and retryability. Abandoned generations cannot update a newer response.

## Voice

Connect to `/ws/voice/{session_id}` from an allowed origin. Send `{"type":"authenticate","token":"…"}` within five seconds. Wait for `ready` before sending binary 640-byte frames of mono PCM16 little-endian audio at 16 kHz. The gateway sends `audio_start` before variable-size 24 kHz PCM16 frames. For provider audio, it looks for 24 samples above the noise floor (about −50 dBFS) before starting playback. Once speech starts, it forwards quiet frames too.

An optional `audio_end` lets the browser start a short buffered answer before the provider closes the turn. The client can also start playback at `turn_complete`. In speaker mode the microphone stays closed until the turn completes, the playback queue drains and a 300 ms echo guard expires. **Stop** clears the queue and keeps this guard during the fade. After `interrupt_flush`, discard playback until a newer `audio_start`. An interruption ends the generation without a `turn_complete`. The `source` field distinguishes provider, client, push-to-talk, text, verification and controller events.

A stalled verified read can reconnect before speech starts. Only preserve the turn if `status` with `phase: "reconnecting"` and the subsequent `ready` both carry the same current `preserve_generation`. The gateway can request a fresh reading of the verified answer once per call. It never repeats a submitted action. After sending an eligible verified answer, the controller checks for silence at 1.25 seconds. A first transcript can earn a 350 ms grace period. If quota permits, a stalled call can reconnect once. For both an in-session retry and a fresh readback, the provider has three seconds from the retry request to start speech. Transcript fragments cannot extend that deadline. A disconnect before speech can use the same bounded recovery if the read remains current and there is no cancellation, new speech, approval or ticket. On timeout the verified answer remains visible. The normal eight-second watchdog applies to streaming audio. See [the client](../frontend/src/lib/voiceClient.ts) and [controller](../backend/app/voice/session_controller.py) for pause, interruption and fallback behavior.

Events `transcript_partial` and `transcript_final` carry the role and text. Tool cards share the SSE shape. The `turn_complete` event includes revision, trace, grounding information, a boolean `refreshed`, the input route `voice_route` and optional timings in `voice_ms`. A `verified_read` uses a server-recognized loan question or explicit card lookup and Gemini speech. A `native` turn uses Gemini input. Earlier records can omit this field. All times below are milliseconds.

- `endpoint_to_tool`, `transcript_wait`, `dispatch`, `result_to_pcm` and `endpoint_to_pcm` can overlap. The endpoint is when the gateway finishes sending the explicit end-of-speech event or commits a local read at the same speech boundary. On a local read, `endpoint_to_tool` measures local selection and dispatch scheduling. The acceptance clock starts at the end of synthetic speech and includes detection and recognition time. Missing values mean the event was not observed.
- `result_to_recovery` measures the delay from sending the verified result to starting recovery. `discard_wait` measures time spent waiting for an unverified reply to finish before switching connections. `upstream_gap` is the largest gap between received audio chunks after accounting for audio already buffered at the gateway.
- Browser metrics include `playback_schedule_ms` from first PCM receipt to scheduled playback, `first_scheduled_ms` from the first tagged event, `queue_depth_ms`, `flush_ms` and `playback_gap_ms`, the largest gap on the playback timeline. These metrics exclude physical device output. Progress text and the push-to-talk wait tone cannot satisfy the speech timer.

When a currency correction is required, the client can receive a verified text `delta` before speech. The final assistant transcript replaces the provisional answer in that turn. An unverified USD readback produces no audio and finishes with `text_only: true`. The verified bill card remains visible. A recovered read-only projection may set `refreshed: true`. No local audio test opens this socket.

## Operator and internal API

Operator routes include GET /api/telemetry/traces, GET /api/telemetry/summary, POST /api/chaos/config with preset, POST /api/policies/reload and POST /api/demo/reset. Presets are normal, slow_payments, payments_unavailable, policy_unavailable, lost_receipt and resilience. Faults apply to the current session. Policy reload validates the full YAML before replacing the catalog. A changed rule needs a changed version.

The gateway sends authenticated loopback GET requests to /mock/{system}/snapshot for crm, loans or cards, payments, policies and servicing. Loans and cards share the core service. POST /mock/servicing/requests accepts an approved operation. Internal headers carry the shared secret and trusted tenant, customer, session, account and attempt. UI requests never contain that secret.
