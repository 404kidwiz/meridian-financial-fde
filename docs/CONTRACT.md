# Service contracts

## Browser API

All JSON paths below are same-origin. The demo issuer accepts an allowlisted customer and workflow. Supply its bearer token on subsequent requests. Use the old token when changing selection to retire the prior session. Do not send model credentials to the browser.

| Method and path | Input and output |
| --- | --- |
| POST /api/auth/session | customer_id, workflow_id, operator. Returns token, session_id, active_account_id, customer summary, scopes, revision and independent text and voice capabilities |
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

Connect to `/ws/voice/{session_id}` from an allowed origin. Send `{"type":"authenticate","token":"…"}` within five seconds. Wait for ready before audio. Use binary 640-byte input frames, PCM16 little-endian mono at 16 kHz. Output starts with audio_start and continues in variable-size 24 kHz PCM16 frames. After interrupt_flush discard playback until a newer audio_start. Its source distinguishes provider, client, push_to_talk, text, verification, audio_stall and controller events. An interruption terminates that generation without a turn_complete. The next answer needs a new generation. An eight-second response watchdog resets on streamed chunks and triggers bounded recovery when playback stalls. JSON transcript_partial and transcript_final carry the role and text. Tool cards share the SSE shape. turn_complete includes revision, trace and grounding information. See [the client](../frontend/src/lib/voiceClient.ts) and [controller](../backend/app/voice/session_controller.py) for mute, verification pause, interruption, stop and recovery.

The voice completion event also carries a boolean `refreshed` and a numeric `voice_ms` object. Optional fields are `endpoint_to_tool`, `transcript_wait`, `dispatch`, `result_to_pcm` and `endpoint_to_pcm`. Endpoint means the gateway finished sending the explicit end-of-speech event. The tool and audio intervals overlap with the end-to-end interval. Missing fields mean the corresponding event was not observed. Browser metrics for the current generation include `playback_schedule_ms` from PCM receipt to scheduled playback, `first_scheduled_ms` from the first tagged event, `queue_depth_ms` and `flush_ms`. None measure audible device output. Progress text and the optional push-to-talk wait tone cannot satisfy the speech timer.

When a currency correction is required, the client can receive a verified text `delta` before speech. The final assistant transcript replaces the provisional answer in that turn. An unverified USD readback produces no audio and finishes with `text_only: true`. The verified bill card remains visible. A recovered read-only projection may set `refreshed: true`. No local audio test opens this socket.

## Operator and internal API

Operator routes include GET /api/telemetry/traces, GET /api/telemetry/summary, POST /api/chaos/config with preset, POST /api/policies/reload and POST /api/demo/reset. Presets are normal, slow_payments, payments_unavailable, policy_unavailable, lost_receipt and resilience. Faults apply to the current session. Policy reload validates the full YAML before replacing the catalog. A changed rule needs a changed version.

The gateway sends authenticated loopback GET requests to /mock/{system}/snapshot for crm, loans or cards, payments, policies and servicing. Loans and cards share the core service. POST /mock/servicing/requests accepts an approved operation. Internal headers carry the shared secret and trusted tenant, customer, session, account and attempt. UI requests never contain that secret.
