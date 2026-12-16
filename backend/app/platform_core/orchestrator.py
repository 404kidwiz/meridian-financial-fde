"""Shared execution boundary for guided text, OpenRouter and native Live tools."""

import asyncio
import re
from app.config import settings
from app.domains.guided import denied, refuses_action
from app.platform_core import action_guard as guard, llm_client, telemetry, tool_registry as registry
from app.platform_core.state_store import TurnContext, SessionState


async def begin_turn(session: SessionState) -> TurnContext:
    async with session.lock:
        session.generation += 1
        return TurnContext(generation=session.generation)


async def interrupt(session, generation):
    async with session.lock:
        if session.generation == generation:
            session.generation += 1


async def withdraw_review(session, turn, message):
    """A spoken refusal can arrive without a model function call."""
    if not session.pending_action_id or not refuses_action(message):
        return
    async with session.lock:
        if session.current(turn) and session.pending_action_id:
            await guard.supersede(session, "Request declined.")
            session.revision += 1


def mode(s):
    return "Degraded" if s.text_degraded else "Live" if settings.openrouter_api_key else "Guided"


def forbidden(s, message, args):
    return (
        denied(s, message)
        or bool(
            re.search(
                r"\b(cust_\w+|customer_id|tenant_id|session_id|account_id|LN-\d+|(?<!TXN-)CC-\d+)\b",
                message,
                re.I,
            )
        )
        or bool(
            {"customer_id", "tenant_id", "account_id", "session_id", "principal_id", "workflow_id"}
            & args.keys()
        )
    )


async def execute(session, turn, message, *, tool_name=None, arguments=None, channel="text"):
    s = session
    if not s.current(turn):
        return []
    voice = channel == "voice"
    trace = telemetry.start(
        s, turn, "Gemini Live" if voice else "OpenRouter" if settings.openrouter_api_key else "Guided"
    )
    outcome = "interrupted"
    try:
        args = arguments or {}
        refused = refuses_action(message)
        if forbidden(s, message, args):
            result = {
                "text": "I can only help with your selected account. Switch customers to view another demo account."
            }
            outcome = "denied"
        else:
            with telemetry.span("planning"):
                if voice:
                    name = tool_name
                else:
                    name, args = registry.parse(s, message)
                    if settings.openrouter_api_key and not refused and name == "help":
                        try:
                            proposed = await llm_client.plan(s, message)
                            # Let the provider interpret free-form language. Keep guided commands
                            # deterministic and require explicit language for proposals or review.
                            if proposed[0] not in registry.ACTIONS | {"review_request"}:
                                name, args = proposed
                            trace.data["selection"] = "model" if proposed[0] == name else "guided"
                            trace.data["provider"] = "OpenRouter"
                        except Exception:
                            trace.data["provider"] = "Degraded"
                    else:
                        trace.data["provider"] = "Guided"
            if not s.current(turn):
                return []
            with telemetry.span("dispatch"):
                if refused and name in registry.ACTIONS | {"review_request", "help"}:
                    result = {"text": "I won't submit a request."}
                else:
                    result = await registry.handle(s, name, args, message)
            outcome = "completed"
        cards = [x for x in [result.get("calculation"), *result.get("additional_calculations", [])] if x]
        text = result["text"]
        events = []
        async with s.lock:
            if not s.current(turn):
                outcome = "interrupted"
                return []
            s.revision += 1
            if not voice and trace.data["provider"] != "Guided":
                s.text_degraded = trace.data["provider"] == "Degraded"
            if refused and s.workflow_id == "credit_cards":
                s.last_scenario = None
            if "last_scenario" in result:
                if s.pending_action_id and result["last_scenario"] != s.last_scenario:
                    await guard.supersede(s, "Scenario changed. Review the updated terms.")
                s.last_scenario = result["last_scenario"]
            if "currency" in result:
                s.currency = result["currency"]
                if s.currency != "awaiting_usd" or "currency_strategy" in result:
                    s.currency_strategy = result.get("currency_strategy")
            if s.pending_action_id and (
                refused or s.currency == "awaiting_usd" or result.get("supersede")
            ):
                await guard.supersede(s, "Please review the new terms.")
            for card in cards:
                events.append(turn.event("calculation", **card))
            proposal = None
            if result.get("proposal"):
                proposal = await guard.prepare(s, result["proposal"])
            elif result.get("review"):
                proposal = guard.pending(s)
                if proposal:
                    proposal["review_action_id"] = proposal["action_id"]
                else:
                    text = "This review has expired. Please request the action again."
            if proposal:
                events.append(turn.event("pending_action", **proposal))
            with telemetry.span("synthesis"):
                warning = telemetry.grounding_warning(text, [*cards, proposal])
                trace.data["grounding_warning"] = warning
                delta = turn.event("delta", text=text)
                if voice and result.get("currency") == "awaiting_usd":
                    delta["ask_usd"] = True
                events.append(delta)
            if any(x.get("missing_fields") for x in cards):
                outcome = "partial"
            s.last_completed_turn_id = turn.turn_id
            s.history = (
                s.history
                + [
                    {"role": "user", "content": telemetry.redact(message)[:500]},
                    {"role": "assistant", "content": text[:800]},
                ]
            )[-12:]
            events.append(
                turn.event(
                    "done",
                    revision=s.revision,
                    trace_id=turn.trace_id,
                    grounding_warning=warning,
                    pending_action_id=s.pending_action_id,
                    text_mode=mode(s),
                )
            )
            return events
    except asyncio.CancelledError:
        outcome = "interrupted"
        raise
    except Exception:
        outcome = "failed"
        raise
    finally:
        trace.finish(outcome)
