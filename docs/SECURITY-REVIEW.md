# Meridian security review

**Historical review · December 14, 2026.** The review covered the application source and a keyless test environment for a private, synthetic demonstration. It excluded public hosting, production identity, provider retention and physical audio devices. See the [December 15 release checks](FINAL-QA.md) for later regression tests.

## Findings resolved in the local build

1. **Session expiry during confirmation.** An account or policy lookup could outlive a session that was valid when the HTTP request began. Before the fix, a test that expired the session during this lookup received HTTP 200. The [approval guard](../backend/app/platform_core/action_guard.py#L238) now checks expiry after loading the action, including when it [reacquires the session lock](../backend/app/platform_core/action_guard.py#L502). The [regression test](../backend/tests/test_release_safety.py#L55) requires HTTP 401 and zero calls to the submission connector. Already claimed writes retain their recovery path.
2. **Voice transcript visibility.** The controller previously forwarded raw transcript text to the browser. It now [redacts partial and final captions](../backend/app/voice/session_controller.py#L163-L171) for both speakers and suppresses trailing digits in partial captions. A [simulated stream](../backend/tests/test_release_safety.py#L91) checks that a split numeric code and a complete email address stay out of caption events while the final dollar amount remains visible. This is pattern matching. An incomplete email fragment, spoken number words or an unexpected format may still be visible.

## What the reviewer can verify

| Boundary | Evidence | Limit |
| --- | --- | --- |
| Session ownership | [JWT validation](../backend/app/auth/jwt_guard.py#L32) matches server-held claims. The [voice route](../backend/app/api/voice_routes.py#L47) checks origin, rejects URL parameters and authenticates the first frame. [Mock requests](../backend/app/mock_enterprise/context.py#L26) require a separate internal secret and account scope. | [The issuer](../backend/app/api/auth_routes.py#L36-L37) lets a local reviewer choose an allowlisted persona. Anyone with access can request operator privileges if enabled. |
| Approval and verification | Only [HTTP confirmation and verification](../backend/app/api/action_routes.py#L36) can submit. Signed terms bind the account, scenario and policy. Monetary actions [above $1,000](../backend/app/platform_core/action_guard.py#L105) require the on-screen code. Three incorrect entries exhaust the customer budget for five minutes. | The [simulated inbox](../backend/app/platform_core/action_guard.py#L412) is on the same device. It demonstrates the flow without proving possession of a second factor. Attempt limits live in one worker. |
| Replay protection | [SQLite uniqueness](../backend/app/mock_enterprise/db.py#L25) covers action IDs and tenant, customer, operation and idempotency key. [Servicing](../backend/app/mock_enterprise/db.py#L170) matches the immutable terms and writes the receipt and creation audit transactionally. | Replay protection applies to the original action. A separately approved new action is a new request. A ticket represents a simulated request only. |
| Data and transport | [Security middleware and response controls](../backend/app/main.py#L78-L92) enforce POST origin checks, disable caching, set security headers and suppress validation inputs. [Trace records](../backend/app/platform_core/telemetry.py#L17) use a session pseudonym. [OpenRouter](../backend/app/platform_core/llm_client.py#L54-L55) receives filtered text. | The server can recognize eligible loan reads in memory and send Gemini the verified answer to speak. [Native input and fallbacks](../backend/app/voice/gemini_live.py) send Gemini microphone audio before transcription. Caption filtering cannot sanitize audio. Never speak a code or use real customer details. |

## Historical local release checks (December 14, 2026)

At this checkpoint **56 focused tests** passed in an isolated copy of the backend and workflow files without the project environment file. Ruff passed on the guard and safety tests. Run from the backend directory in a clean source extraction.

```bash
uv sync --frozen
uv run --frozen ruff check app/platform_core/action_guard.py tests/test_release_safety.py
uv run --frozen pytest -q tests/test_release_safety.py tests/test_action_guard.py \
  tests/test_resilience_and_security.py tests/test_mock_enterprise.py \
  tests/test_voice_routes.py tests/test_voice_controller.py
```

The new tests also verify [disabled demo issuance](../backend/tests/test_release_safety.py#L14), operator cutoff for existing and new sessions, and generic validation errors. One intermediate run caught a stale timer assertion during concurrent controller edits. The full focused rerun passed after the timer correction.

Keep the [development server](../scripts/dev.sh#L9) and [Compose port](../docker-compose.yml#L5) on loopback. For a customer-only walkthrough, set `ALLOW_OPERATOR=false` and restart. `DEMO_MODE=false` disables new persona issuance. Changing that setting alone does not provide production authentication. Operators should coordinate [demo resets](../backend/app/mock_enterprise/__init__.py#L34) because they clear simulated requests across the entire demo tenant and restore the shared policy catalog. See [private deployment notes](DEPLOY_GCP.md) before moving off localhost.
