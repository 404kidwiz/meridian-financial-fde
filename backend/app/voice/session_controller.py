"""One authenticated call. Turns, tools and retries share the session generation."""

import asyncio
import json
import logging
import math
import re
import time
from contextlib import AsyncExitStack, suppress
from dataclasses import dataclass, field

from google.genai.types import FunctionCall, LiveServerMessage

from app.domains.guided import AMOUNT_TOOLS, FOREIGN, USD, amount
from app.platform_core import orchestrator, telemetry, tool_registry
from app.platform_core.state_store import SessionState, TurnContext
from app.platform_core.voice_reads import VoiceReads
from app.voice import gemini_live
from app.voice.compact import compact_result
from app.voice.transport import Browser, Command, Provider

SETUP_TIMEOUT = 10
ANSWER_TIMEOUT = 8
TRANSCRIPT_TIMEOUT = 0.8
SETTLED_TRANSCRIPT_TIMEOUT = 0.15
ACCOUNT_READS = frozenset(
    {"early_payoff", "last_payment", "failed_payments", "explain_payment", "next_payment"}
)
active_calls: dict[str, "Call"] = {}
log = logging.getLogger("meridian.voice")


async def push_context_delta(session_id: str, delta: dict):
    call = active_calls.get(session_id)
    if call:
        try:
            await call.delta(delta)
        except asyncio.QueueFull:
            # A slow voice connection cannot roll back a committed text action.
            call.stop.set()


def content(role: str, text: str):
    return {"role": role, "parts": [{"text": text}]}


def context(session: SessionState, history=False):
    turns = []
    if history:
        for item in session.history[-6:]:
            # Customer messages remain untrusted user content. Suppress possible codes.
            text = re.sub(r"\b\d{6}\b", "[redacted]", item["content"][:500])
            turns.append(content("user" if item["role"] == "user" else "model", text))
    state = {
        "workflow": session.workflow_id,
        "account_suffix": session.active_account_id[-4:],
        "scenario": session.last_scenario,
        "revision": session.revision,
        "pending_review": bool(session.pending_action_id),
    }
    return turns + [content("model", "Current verified servicing context: " + json.dumps(state))]


@dataclass
class Reply:
    turn: TurnContext
    reads: VoiceReads
    replacement: bool = False
    timings: dict[str, float] = field(default_factory=dict)
    result_sent: float | None = None
    last_transcript: float | None = None
    discarded_turn: asyncio.Event | None = None
    customer: str = ""
    assistant: str = ""
    input_done: bool = False
    transcription_finished: bool | None = None
    final_input: asyncio.Event = field(default_factory=asyncio.Event)
    audio: bool = False
    silent_retried: bool = False
    evidence: list = field(default_factory=list)
    verified_text: str = ""
    selected_call_id: str | None = None
    calls: dict[str, asyncio.Task] = field(default_factory=dict)
    canceled: set[str] = field(default_factory=set)


def elapsed_ms(start: float) -> float:
    return round((time.monotonic() - start) * 1000, 2)


def _settled_read_only(session: SessionState, reply: Reply, name: str) -> bool:
    """Shorten stability wait only when an unflagged read-only transcript is clearly complete."""
    if name not in ACCOUNT_READS | {"simulate_prepayment", "compare_payment"}:
        return False
    text = reply.customer.strip()
    if not text or not text.endswith((".", "?")):
        return False
    if name in {"simulate_prepayment", "compare_payment"}:
        # Keep the full stability window when currency is missing/foreign or a bare number trails.
        if FOREIGN.search(text) or not USD.search(text) or re.search(r"\d[.?!]*$", text):
            return False
        parsed = amount(text)
        if parsed is None or parsed <= 0:
            return False
    if reply.replacement:
        intent = tool_registry.parse(session, text)[0]
        narrower = intent == "simulate_prepayment" and name == "compare_payment"
        if intent != name and not narrower:
            return False
    return True


class Call:
    def __init__(self, session: SessionState, browser: Browser, paused=False):
        self.session = session
        self.browser = browser
        self.paused = paused
        self.text_active = self.ready = False
        self.stop = asyncio.Event()
        self.rotate = asyncio.Event()
        self.reason = ""
        self.handle = None
        self.reply: Reply | None = None
        self.last_turn: TurnContext | None = None
        self.queue: asyncio.Queue[Command] = asyncio.Queue(64)
        self.timer = None
        self.ticket = None
        self.read_tickets = set()
        self.setup_ms = 0
        self.endpoint: float | None = None
        self.ignore_output = False
        self.awaiting_replacement = False
        self.tool_lock = asyncio.Lock()
        self.tasks = set()
        self.recovered_silence = False
        self.stable = False

    def command(self, kind, data, generation=None):
        self.queue.put_nowait(Command(kind, data, generation))

    def emit(self, reply, kind, **data):
        if self.reply is reply and self.session.current(reply.turn):
            if kind in ("transcript_partial", "transcript_final"):
                text = telemetry.redact(data["text"])
                # Hide incomplete digit runs too. Later chunks may turn them into a code.
                if kind == "transcript_partial":
                    text = re.sub(r"\d[\d -]*$", "…", text)
                data["text"] = text
            self.browser.emit(reply.turn.event(kind, **data), reply.turn.generation)

    def recover(self, reason):
        self.reason = reason
        self.ready = False
        self.rotate.set()

    def timer_for(self, reply: Reply | None):
        if self.timer:
            self.timer.cancel()
            self.timer = None
        if reply and not reply.calls and not self.paused:

            def expired():
                if self.timer is handle and self.reply is reply and self.session.current(reply.turn):
                    self.recover("stalled")

            handle = asyncio.get_running_loop().call_later(ANSWER_TIMEOUT, expired)
            self.timer = handle

    async def begin(self):
        turn = await orchestrator.begin_turn(self.session)
        self.reply = Reply(turn, VoiceReads(self.session, turn), replacement=self.awaiting_replacement)
        self.awaiting_replacement = False
        self.last_turn = turn
        self.ignore_output = False
        return self.reply

    async def flush(self, local=False, source="controller"):
        self.timer_for(None)
        reply, self.reply = self.reply, None
        self.ignore_output = True
        if not reply:
            return
        self.awaiting_replacement = source in {"provider", "push_to_talk"}
        reply.reads.close()
        for task in reply.calls.values():
            task.cancel()
        await orchestrator.interrupt(self.session, reply.turn.generation)
        telemetry.annotate(reply.turn.trace_id, {"interruption_source": source})
        self.browser.emit(reply.turn.event("interrupt_flush", source=source))
        # Explicit local stops do not imply a Gemini interruption boundary.
        # Retire the whole upstream rather than misattribute its late audio.
        if local and self.ready:
            self.handle = None
            self.stable = True  # A local stop requests an intentional rotation.
            self.recover("disconnect")

    async def delta(self, delta):
        kind = delta.get("kind")
        if kind == "retire":
            self.stop.set()
            return
        if kind == "text_start":
            self.text_active = True
            await self.flush(local=True, source="text")
            return
        if kind == "text_done":
            self.text_active = False
        if self.ready:
            self.command("context", context(self.session))
            await self.readback()
        if (ticket := delta.get("ticket_id")) and ticket not in self.read_tickets:
            self.ticket = ticket
            await self.readback()

    async def readback(self):
        if not self.ticket or not self.ready or self.text_active or self.paused or self.reply:
            return
        ticket, self.ticket = self.ticket, None
        self.read_tickets.add(ticket)
        reply = await self.begin()
        reply.input_done = True
        self.command(
            "readback",
            [
                content(
                    "user",
                    f"Read this verified service request ticket once: {ticket}. "
                    "It was requested, not settled. Do not call a tool.",
                )
            ],
            reply.turn.generation,
        )
        self.timer_for(reply)

    async def control(self, message: dict):
        kind = message.get("type")
        if kind == "stop":
            self.stop.set()
        elif kind == "verification" and type(message.get("paused")) is bool:
            self.paused = message["paused"]
            if self.paused:
                await self.flush(local=True, source="verification")
            else:
                await self.readback()
        elif kind == "interrupt":
            await self.flush(local=True, source="client")
        elif kind == "push_to_talk" and self.ready and not self.paused:
            if message.get("active") is True:
                await self.flush(source="push_to_talk")
                self.command("begin_audio", {})
            elif message.get("active") is False:
                self.command("end_audio", {})
        elif (
            kind == "metrics"
            and self.last_turn
            and message.get("generation") == self.last_turn.generation
        ):
            measurements = {
                k: round(v, 2)
                for k, v in message.items()
                if k in ("first_scheduled_ms", "queue_depth_ms", "flush_ms", "playback_schedule_ms")
                and type(v) in (float, int)
                and 0 <= v <= 300000
                and math.isfinite(v)
            }
            telemetry.annotate(self.last_turn.trace_id, measurements)

    def audio(self, data):
        if self.ready and not self.paused and not self.text_active:
            self.command("audio", data)

    async def status(self, reply: Reply):
        while True:
            event = await reply.turn.events.get()
            if self.reply is reply and self.session.current(reply.turn):
                self.browser.emit(event, reply.turn.generation)

    async def verified_input(self, reply: Reply, name: str):
        # Only read-only tools can overlap the provider's planning time. Keep the
        # full post-call guard for requests and never accept interim-only input.
        started = time.monotonic()
        while not reply.final_input.is_set():
            boundary = started
            window = TRANSCRIPT_TIMEOUT
            if (
                name in ACCOUNT_READS | {"simulate_prepayment", "compare_payment"}
                and self.endpoint
                and reply.last_transcript
                and reply.transcription_finished is None
            ):
                boundary = max(self.endpoint, reply.last_transcript)
                if _settled_read_only(self.session, reply, name):
                    window = min(TRANSCRIPT_TIMEOUT, SETTLED_TRANSCRIPT_TIMEOUT)
            delay = boundary + window - time.monotonic()
            if delay <= 0:
                if reply.transcription_finished is None and reply.customer.strip():
                    reply.final_input.set()
                    self.finalize_input(reply)
                break
            try:
                await asyncio.wait_for(reply.final_input.wait(), delay)
            except TimeoutError:
                # Recheck after every deadline. A correction extends stability.
                continue

    def launch(self, reply: Reply, call: FunctionCall, *, refresh=False):
        self.timer_for(None)
        task = asyncio.create_task(self.tool(reply, call, refresh=refresh))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        reply.calls[call.id] = task

    async def tool(self, reply: Reply, call, *, refresh=False):
        turn = reply.turn
        self.timer_for(None)
        try:
            if self.endpoint is not None:
                reply.timings.setdefault("endpoint_to_tool", elapsed_ms(self.endpoint))
            reply.reads.start(call.name)
            waiting = time.monotonic()
            if call.name in AMOUNT_TOOLS or reply.replacement:
                await self.verified_input(reply, call.name)
            if reply.replacement and not refresh:
                # An interrupted intent can return under a new ID before the
                # replacement transcript settles. Select only after the wait.
                intent = tool_registry.parse(self.session, reply.customer)[0]
                narrower = intent == "simulate_prepayment" and call.name == "compare_payment"
                if (
                    not reply.final_input.is_set()
                    or not reply.customer.strip()
                    or reply.selected_call_id
                    or (intent != call.name and not narrower)
                ):
                    self.respond(
                        reply, call, {"error": "Unverified replacement. Ask for clarification."}
                    )
                    return
                reply.selected_call_id = call.id
            reply.timings["transcript_wait"] = elapsed_ms(waiting)
            async with self.tool_lock:
                if self.reply is not reply or not self.session.current(turn):
                    return
                watcher = asyncio.create_task(self.status(reply))
                try:
                    dispatch = time.monotonic()
                    name = call.name
                    # Only the customer can add a rate explanation to a projection.
                    # Both tools share the same amount and strategy validation.
                    if name == "compare_payment" and reply.final_input.is_set():
                        intent, _ = tool_registry.parse(self.session, reply.customer)
                        if intent == "simulate_prepayment":
                            name = intent
                    with reply.reads.bind():
                        events = await orchestrator.execute(
                            self.session,
                            turn,
                            reply.customer
                            if reply.final_input.is_set() or call.name not in AMOUNT_TOOLS
                            else "",
                            tool_name=name,
                            arguments=call.args or {},
                            channel="voice",
                        )
                    reply.timings["dispatch"] = elapsed_ms(dispatch)
                finally:
                    watcher.cancel()
                    await asyncio.gather(watcher, return_exceptions=True)
                if (
                    self.reply is not reply
                    or not self.session.current(turn)
                    or call.id in reply.canceled
                ):
                    return
                result = {}
                for event in events:
                    kind = event["type"]
                    if kind in ("calculation", "pending_action", "error", "status"):
                        self.browser.emit(event, turn.generation)
                    if kind in ("calculation", "pending_action"):
                        reply.evidence.append(event)
                        value = {
                            k: v
                            for k, v in event.items()
                            if k
                            not in (
                                "turn_id",
                                "action_id",
                                "review_action_id",
                                "seq",
                                "generation",
                                "expires_at",
                            )
                        }
                        if kind == "calculation":
                            result.setdefault("calculations", []).append(value)
                        else:
                            result[kind] = value
                    if kind == "delta":
                        result["answer"] = result.get("answer", "") + event["text"]
                reply.verified_text = result.get("answer", "")
                if refresh:
                    # No provider function ID exists. Discard the entire
                    # unsupported answer before requesting one fresh readback.
                    await asyncio.wait_for(reply.discarded_turn.wait(), ANSWER_TIMEOUT)
                    if self.reply is reply and self.session.current(turn):
                        text = telemetry.redact(reply.verified_text) or "I couldn't verify this answer."
                        self.command(
                            "readback",
                            [
                                content(
                                    "user",
                                    "Read only this verified answer in one sentence. Do not call a tool: "
                                    + text,
                                )
                            ],
                            turn.generation,
                        )
                else:
                    self.respond(reply, call, compact_result(result))
        except asyncio.QueueFull:
            self.recover("backlog")
        except Exception:  # noqa: BLE001 - Never forward raw tool or provider exceptions.
            if refresh:
                self.recover("stalled")
            else:
                self.respond(
                    reply, call, {"error": "Unable to check this request. Ask the customer to retry."}
                )
        finally:
            reply.calls.pop(call.id, None)
            if self.reply is reply:
                self.timer_for(reply)

    def respond(self, reply, call, response):
        if self.reply is reply and self.session.current(reply.turn) and call.id not in reply.canceled:
            self.command(
                "result", {"id": call.id, "name": call.name, "response": response}, reply.turn.generation
            )

    def finish(self, reply):
        reply.reads.close()
        self.endpoint = None
        self.timer_for(None)
        if not reply.assistant:
            reply.assistant = reply.verified_text
        if reply.assistant:
            self.emit(reply, "transcript_final", role="assistant", text=reply.assistant)
        warning = telemetry.grounding_warning(reply.assistant, reply.evidence)
        telemetry.annotate(
            reply.turn.trace_id,
            {
                "setup_ms": self.setup_ms,
                "grounding_warning": warning,
                **{f"{key}_ms": value for key, value in reply.timings.items()},
            },
        )
        self.emit(
            reply,
            "turn_complete",
            trace_id=reply.turn.trace_id,
            revision=self.session.revision,
            pending_action_id=self.session.pending_action_id,
            grounding_warning=warning,
            voice_ms=reply.timings,
            refreshed=reply.discarded_turn is not None,
        )
        self.reply = None

    def finalize_input(self, reply):
        if not reply.input_done:
            reply.input_done = True
            if reply.customer:
                self.emit(reply, "transcript_final", role="customer", text=reply.customer)
            self.timer_for(reply)

    async def message(self, msg: LiveServerMessage):
        update = msg.session_resumption_update
        if update:
            self.handle = update.new_handle if update.resumable else None
        if msg.go_away:
            self.recover("go_away")
            return
        if msg.tool_call_cancellation and self.reply:
            for cid in msg.tool_call_cancellation.ids or []:
                self.reply.canceled.add(cid)
                if task := self.reply.calls.get(cid):
                    task.cancel()
        sc = msg.server_content
        if sc and sc.interrupted:
            await self.flush(source="provider")
        if self.paused or self.text_active or self.session.retired or not self.ready:
            return
        inp = sc.input_transcription if sc else None
        if self.ignore_output and not (inp and inp.text):
            return
        if not self.reply and not (
            inp or msg.tool_call or (sc and (sc.model_turn or sc.output_transcription))
        ):
            return
        reply = self.reply or await self.begin()
        if not self.session.current(reply.turn):
            return
        if inp:
            reply.transcription_finished = inp.finished
            if inp.text:
                if not reply.customer and not reply.input_done:
                    reply.reads.start()
                reply.last_transcript = time.monotonic()
                reply.customer += inp.text
                if not inp.finished:
                    self.timer_for(reply)
                self.emit(reply, "transcript_partial", role="customer", text=reply.customer)
            if inp.finished and not reply.final_input.is_set():
                reply.final_input.set()
                self.finalize_input(reply)
        if msg.tool_call:
            calls = msg.tool_call.function_calls or []
            intent = None
            if reply.customer and reply.transcription_finished is not False:
                intent = tool_registry.parse(self.session, reply.customer)[0]
            if len(calls) > 1 and intent:
                calls = sorted(calls, key=lambda item: item.name != intent)
            for call in calls:
                if not call.id or call.id in reply.calls or call.id in reply.canceled:
                    continue
                if reply.discarded_turn or reply.silent_retried:
                    # A readback must never acknowledge a new tool or action.
                    # Stop this provider stream and retain the verified text.
                    self.recover("stalled")
                    return
                # A provider can reissue an interrupted lookup under a *new*
                # call ID. One journey owns the turn, including compound reads.
                if (
                    reply.selected_call_id
                    or len(reply.calls) >= 8
                    or (
                        not reply.replacement
                        and intent in ACCOUNT_READS
                        and call.name in ACCOUNT_READS
                        and call.name != intent
                    )
                ):
                    self.respond(
                        reply, call, {"error": "Lookup declined. Answer only the current question."}
                    )
                    continue
                if not reply.replacement:
                    reply.selected_call_id = call.id
                self.launch(reply, call)
        if not sc or sc.interrupted:
            return
        # Live occasionally reuses a prior answer without calling a tool.
        # Only recover unambiguous read-only intents with no amount or action.
        if (
            not reply.discarded_turn
            and not reply.calls
            and not reply.verified_text
            and not reply.audio
            and reply.customer
            and not reply.canceled
            and (not reply.replacement or reply.final_input.is_set())
            and (sc.output_transcription or sc.model_turn)
        ):
            name, _ = tool_registry.parse(self.session, reply.customer)
            if name in ACCOUNT_READS:
                self.finalize_input(reply)
                reply.discarded_turn = asyncio.Event()
                self.launch(reply, FunctionCall(id="local_refresh", name=name, args={}), refresh=True)
        if reply.discarded_turn and not reply.discarded_turn.is_set():
            if sc.turn_complete:
                reply.discarded_turn.set()
            return
        if sc.output_transcription and sc.output_transcription.text:
            self.finalize_input(reply)
            self.timer_for(reply)
            reply.assistant += sc.output_transcription.text
            self.emit(reply, "transcript_partial", role="assistant", text=reply.assistant)
        if sc.model_turn:
            for part in sc.model_turn.parts or []:
                blob = part.inline_data
                if not blob or not blob.data or not (blob.mime_type or "").startswith("audio/pcm"):
                    continue
                self.finalize_input(reply)
                self.timer_for(reply)
                if not reply.audio:
                    self.recovered_silence = False
                    self.stable = True
                    reply.audio = True
                    if self.endpoint is not None:
                        reply.timings["endpoint_to_pcm"] = elapsed_ms(self.endpoint)
                    if reply.result_sent is not None:
                        reply.timings["result_to_pcm"] = elapsed_ms(reply.result_sent)
                    self.emit(reply, "audio_start")
                self.browser.emit(blob.data, reply.turn.generation)
        if sc.turn_complete and not reply.calls:
            if reply.audio:
                self.finish(reply)
                await self.readback()
            elif (
                reply.verified_text
                and not reply.silent_retried
                and not reply.discarded_turn
                and self.ready
            ):
                # Recover a silent post-tool turn once on the same live stream.
                reply.silent_retried = True
                reply.assistant = ""
                telemetry.annotate(reply.turn.trace_id, {"silent_audio_retried": True})
                text = telemetry.redact(reply.verified_text) or "I couldn't verify this answer."
                try:
                    self.command(
                        "readback",
                        [
                            content(
                                "user",
                                "Speak this verified answer now in one short sentence without calling a tool: "
                                + text,
                            )
                        ],
                        reply.turn.generation,
                    )
                    self.timer_for(reply)
                except asyncio.QueueFull:
                    self.recover("backlog")
            else:
                self.recover("silent")

    async def writer(self, provider: Provider):
        while True:
            # Muting or losing the input track can stop frames mid-utterance.
            if getattr(provider, "active", False):
                try:
                    command = await asyncio.wait_for(self.queue.get(), 0.8)
                except TimeoutError:
                    command = Command("end_audio", {})
            else:
                command = await self.queue.get()
            if command.generation is not None and command.generation != self.session.generation:
                continue
            if command.kind == "result" and self.reply and command.data["id"] in self.reply.canceled:
                continue
            was_active = getattr(provider, "active", False)
            async with asyncio.timeout(5):
                await provider.send(command)
            ended = was_active and not provider.active
            if ended:
                self.endpoint = time.monotonic()
            elif not was_active and getattr(provider, "active", False):
                self.endpoint = None
            if (ended or getattr(provider, "preparing", False)) and (
                not self.reply
                and self.ready
                and not self.paused
                and not self.text_active
                and not self.ignore_output
                and not self.session.lock.locked()
            ):
                # Start only immutable reads during a possible pause. The actual
                # end event, not this hint, starts the response deadline.
                reply = await self.begin()
                reply.reads.start()
            if ended and self.reply:
                self.timer_for(self.reply)
            if (
                command.kind == "result"
                and self.reply
                and self.reply.turn.generation == command.generation
            ):
                self.reply.result_sent = time.monotonic()

    async def receiver(self, provider: Provider):
        async for msg in provider.messages():
            await self.message(msg)
            if self.rotate.is_set():
                break

    async def exchange(self, provider):
        tasks = [
            asyncio.create_task(coro)
            for coro in (self.receiver(provider), self.writer(provider), self.rotate.wait())
        ]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def run(self):
        # One ordinary recovery chain: latest safe handle, then one fresh setup.
        # Never replay mic data, in-flight calls or approvals.
        attempted = False
        resume = None
        while not self.stop.is_set() and not self.session.retired:
            using_handle = bool(resume)
            self.stable = False
            self.rotate.clear()
            self.reason = ""
            self.endpoint = None
            self.queue = asyncio.Queue(64)
            setup = False
            try:
                async with AsyncExitStack() as stack:
                    started = time.monotonic()
                    async with asyncio.timeout(SETUP_TIMEOUT):
                        provider = await stack.enter_async_context(
                            gemini_live.connect(self.session.workflow_id, resume)
                        )
                        if not resume:
                            await provider.send(Command("context", context(self.session, history=True)))
                    self.setup_ms = round((time.monotonic() - started) * 1000, 2)
                    connected = time.monotonic()
                    self.ready = setup = True
                    self.handle = None
                    self.ignore_output = bool(resume)
                    self.browser.emit({"type": "ready"})
                    await self.readback()
                    await self.exchange(provider)
            except TimeoutError:
                self.reason = "timeout"
            except Exception as exc:  # noqa: BLE001 - SDK and upstream transport fail with heterogeneous errors.
                self.reason = "disconnect" if setup else ("invalid_handle" if resume else "setup")
                # Provider close reasons carry no customer data or credentials. Without this
                # line a rejected setup was invisible in Cloud Logging.
                log.warning("voice %s failure: %s: %.300s", self.reason, type(exc).__name__, exc)
            finally:
                self.ready = False
            if self.stop.is_set() or self.session.retired:
                return
            reason = self.reason or "disconnect"
            if self.last_turn:
                telemetry.annotate(self.last_turn.trace_id, {"recovery_reason": reason})
            if reason in ("stalled", "silent") and self.reply:
                if self.reply.audio:
                    # Never mark an incomplete spoken answer as a successful turn.
                    await self.flush(source="audio_stall")
                elif self.reply.assistant or self.reply.verified_text:
                    self.finish(self.reply)
                    break
                if self.recovered_silence:
                    break
                self.recovered_silence = True
            # A ready handshake followed by an immediate drop is still part
            # of this recovery chain. Never spin on a failing fresh setup.
            if setup and (self.stable or time.monotonic() - connected >= SETUP_TIMEOUT):
                attempted = False
            resume = (
                self.handle
                if setup and not attempted and not self.reply and reason in ("go_away", "disconnect")
                else None
            )
            await self.flush()
            if (not setup or attempted) and not using_handle:
                break
            attempted = True
            self.browser.emit({"type": "status", "dependency": "voice", "phase": "reconnecting"})
        self.browser.emit(
            {
                "type": "error",
                "scope": "connection",
                "retryable": True,
                "message": "Voice is unavailable. Continue in text or start a new call.",
            }
        )
        with suppress(TimeoutError):
            await asyncio.wait_for(self.browser.queue.join(), 1)

    async def close(self):
        self.stop.set()
        await self.flush()
        await asyncio.gather(*self.tasks, return_exceptions=True)
