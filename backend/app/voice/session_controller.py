"""One authenticated call. Turns, tools and retries share the session generation."""

import asyncio
import json
import logging
import math
import re
import struct
import time
from contextlib import AsyncExitStack, suppress
from dataclasses import dataclass, field
from pathlib import Path

from google.genai.types import FunctionCall, LiveServerMessage

from app.domains.guided import AMOUNT_TOOLS, FOREIGN, USD, amount
from app.platform_core import orchestrator, preview_limits, telemetry, tool_registry
from app.platform_core.state_store import SessionState, TurnContext
from app.platform_core.voice_reads import VoiceReads
from app.voice import gemini_live, quick_read
from app.voice.compact import compact_result
from app.voice.quick_read import ACCOUNT_READS, PROJECTION_READS
from app.voice.transport import Browser, Command, Provider

SETUP_TIMEOUT = 10
ANSWER_TIMEOUT = 8
CARD_INPUT_TIMEOUT = 3.0
INPUT_DRAIN_TIMEOUT = 0.08  # Four 20 ms microphone frames.
RECOVERY_CAUSES = {"backlog", "go_away", "disconnect", "timeout", "stalled", "silent"}
# Bound time waiting for the first packet after a verified result. Preserve
# the separate transcript grace, one-reconnect budget and no-replay guards.
FIRST_SPEECH_TIMEOUT = 1.25
# On either retry, do not let transcript fragments indefinitely postpone
# the verified text fallback while the second stream produces no speech.
RETRY_SPEECH_TIMEOUT = 3.0
DISCARD_GRACE = 0.35
TRANSCRIPT_AUDIO_GRACE = 0.35
TRANSCRIPT_TIMEOUT = 0.8
SETTLED_TRANSCRIPT_TIMEOUT = 0.15
REQUIRES_TRANSCRIPT = AMOUNT_TOOLS | tool_registry.ACTIONS | {"review_request", "clarify_currency"}
USD_READBACK = "What amount in USD should I use?"
MAX_QUESTION_BYTES = 6 * 48000  # Six seconds of mono PCM16 at 24 kHz.
CLARIFICATION = "Could you repeat your question in English?"
CLARIFICATION_PCM = Path(__file__).with_name("clarify.pcm").read_bytes()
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
        "scenario": session.provider_scenario(),
        "awaiting_usd": session.currency == "awaiting_usd",
        "requested_strategy": session.currency_strategy,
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
    first_speech_timer: asyncio.TimerHandle | None = None
    fresh_readback: bool = False
    direct_read: bool = False
    new_speech: bool = False
    last_transcript: float | None = None
    discarded_turn: asyncio.Event | None = None
    customer: str = ""
    assistant: str = ""
    input_done: bool = False
    transcription_finished: bool | None = None
    final_input: asyncio.Event = field(default_factory=asyncio.Event)
    audio: bool = False
    onset_fragment: bytes = b""
    playout_until: float = 0.0
    generation_done: bool = False
    fetching_read: bool = False
    silent_retried: bool = False
    retry_deadline: float | None = None
    ticket_readback: bool = False
    clarifying: bool = False
    evidence: list = field(default_factory=list)
    verified_text: str = ""
    verified_read: bool = False
    usd_audio: bytearray | None = None
    selected_call_id: str | None = None
    calls: dict[str, asyncio.Task] = field(default_factory=dict)
    canceled: set[str] = field(default_factory=set)


def elapsed_ms(start: float) -> float:
    return round((time.monotonic() - start) * 1000, 2)


def _audio_onset(reply: Reply, pcm: bytes) -> bytes:
    # Require 1 ms above -50 dBFS, like the independent live probe. Join
    # sub-millisecond fragments, but never let a single click stop recovery.
    if len(pcm) < 48:
        pcm = reply.onset_fragment + pcm
    reply.onset_fragment = b""
    needed = 24
    for (sample,) in struct.iter_unpack("<h", pcm[: len(pcm) // 2 * 2]):
        if abs(sample) >= 104:
            needed -= 1
            if not needed:
                return pcm
    if len(pcm) < 48:
        reply.onset_fragment = pcm
    return b""


def _unclear_fragment(text: str) -> bool:
    # Whole utterances only. Preserve corrections such as "Um, $2,000 instead",
    # clear yes/no replies and financial terms in other dialects.
    words = re.findall(r"\w+", text.casefold())
    return bool(words) and all(
        re.fullmatch(r"u+h*m*|h+m+|huh|er+m*|qu[eé]|hola|c[oó]mo|espa[nñ]ol", word) for word in words
    )


def _usd_question(text: str) -> bool:
    """Allow only the requested question, with pronunciation and punctuation variants."""
    normalized = re.sub(r"[.,?!]", "", text.lower()).strip()
    return bool(
        re.fullmatch(r"what amount in (?:us dollars|usd|u s dollars|u s d) should i use", normalized)
    )


def _settled_read_only(session: SessionState, reply: Reply, name: str) -> bool:
    """Shorten stability wait only when an unflagged read-only transcript is clearly complete."""
    if name == "review_charge":
        selected = quick_read.select(session, reply.customer)
        return bool(selected and selected[0] == name and reply.customer.strip().endswith((".", "?")))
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
        self.input_space = asyncio.Event()
        self.timer = None
        self.ticket = None
        self.read_tickets = set()
        self.readback_pending = False
        self.setup_ms = 0
        self.endpoint: float | None = None
        self.card_answered = False
        self.ignore_output = False
        self.draining_clarification = False
        self.awaiting_replacement = False
        self.pending_interrupt_ack = False
        self.tool_lock = asyncio.Lock()
        self.tasks = set()
        self.recovered_silence = False
        self.early_recovery_used = False
        self.input_adapter: gemini_live.GeminiLive | None = None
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
            # Partial ASR updates must not restart the entire wait after a
            # card question. Tools, approved tickets and streaming answers
            # keep their existing independent deadlines.
            endpoint = self.endpoint
            waiting_for_card = (
                endpoint is not None
                and self.session.workflow_id == "credit_cards"
                and not reply.selected_call_id
                and not reply.ticket_readback
                and not reply.discarded_turn
                and not reply.audio
                and not reply.verified_text
                and not self.session.pending_action_id
                and not self.ticket
            )

            def expired():
                if self.timer is handle and self.reply is reply and self.session.current(reply.turn):
                    if waiting_for_card:
                        if (
                            self.endpoint == endpoint
                            and self.ready
                            and not self.stop.is_set()
                            and not self.paused
                            and not self.text_active
                        ):
                            reply.timings["card_input_timeout"] = elapsed_ms(endpoint)
                            self.deliver(reply, CLARIFICATION, [CLARIFICATION_PCM])
                            self.finish(reply)
                        return
                    self.recover("stalled")

            timeout = ANSWER_TIMEOUT
            if waiting_for_card:
                timeout = min(timeout, max(0, endpoint + CARD_INPUT_TIMEOUT - time.monotonic()))
            if reply.retry_deadline is not None and not reply.audio:
                timeout = min(timeout, max(0, reply.retry_deadline - time.monotonic()))
            if reply.generation_done and reply.audio:
                # Live can finish generating much faster than realtime. It
                # withholds turn_complete until playout. Allow bounded drain
                # time only after generation_complete, never during a stall.
                drain = reply.playout_until - time.monotonic()
                timeout = max(timeout, min(20, drain + 2))
            handle = asyncio.get_running_loop().call_later(timeout, expired)
            self.timer = handle

    async def begin(self):
        turn = await orchestrator.begin_turn(self.session)
        self.reply = Reply(turn, VoiceReads(self.session, turn), replacement=self.awaiting_replacement)
        self.awaiting_replacement = False
        self.last_turn = turn
        self.ignore_output = False
        self.draining_clarification = False
        return self.reply

    async def flush(self, local=False, source="controller", *, cause=None):
        if self.input_adapter and source != "speech":
            self.input_adapter.discard_input()
        self.timer_for(None)
        reply, self.reply = self.reply, None
        self.ignore_output = True
        self.draining_clarification = False
        self.pending_interrupt_ack = reply is not None and source in {"speech", "push_to_talk"}
        if not reply:
            return
        self.awaiting_replacement = source in {"provider", "push_to_talk", "speech"}
        self.cancel_first_speech(reply)
        reply.reads.close()
        for task in reply.calls.values():
            task.cancel()
        await orchestrator.interrupt(self.session, reply.turn.generation)
        telemetry.annotate(reply.turn.trace_id, {"interruption_source": source})
        # No transcript or identifiers. Lets Cloud Logging show whether replies
        # are being cut off by detected speech (often speaker echo) or the provider.
        reason = cause if cause in RECOVERY_CAUSES else "-"
        log.info("voice interrupt source=%s playing=%s cause=%s", source, reply.audio, reason)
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

    async def _unwind_reply(
        self,
        reply: Reply,
        prev_last_turn: TurnContext | None,
        prev_ignore_output: bool,
        prev_awaiting_replacement: bool,
    ):
        self.cancel_first_speech(reply)
        reply.reads.close()
        if self.reply is reply:
            self.reply = None
        if self.last_turn is reply.turn:
            self.last_turn = prev_last_turn
        if self.reply is None:
            self.ignore_output = prev_ignore_output or self.paused or self.text_active or not self.ready
            self.awaiting_replacement = prev_awaiting_replacement
        await orchestrator.interrupt(self.session, reply.turn.generation)

    async def readback(self):
        if (
            self.readback_pending
            or not self.ticket
            or not self.ready
            or self.text_active
            or self.paused
            or self.reply
        ):
            return
        if self.ticket in self.read_tickets:
            self.ticket = None
            return
        ticket = self.ticket
        prev_last_turn = self.last_turn
        prev_ignore_output = self.ignore_output
        prev_awaiting_replacement = self.awaiting_replacement
        self.readback_pending = True
        reply = None
        recover_backlog = False
        try:
            reply = await self.begin()
            if (
                not self.ready
                or self.text_active
                or self.paused
                or self.reply is not reply
                or self.ticket != ticket
                or ticket in self.read_tickets
                or not self.session.current(reply.turn)
            ):
                await self._unwind_reply(
                    reply, prev_last_turn, prev_ignore_output, prev_awaiting_replacement
                )
                return
            reply.ticket_readback = True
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
            self.ticket = None
            self.read_tickets.add(ticket)
            self.timer_for(reply)
        except asyncio.QueueFull:
            self.ready = False
            if reply is not None:
                await self._unwind_reply(
                    reply, prev_last_turn, prev_ignore_output, prev_awaiting_replacement
                )
            recover_backlog = True
        finally:
            self.readback_pending = False
        if recover_backlog:
            self.recover("backlog")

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
        elif kind == "push_to_talk" and not self.paused:
            if not self.ready:
                # The browser may press just before it sees reconnecting.
                # Retire its old generation, never queue speech for a new socket.
                if message.get("active") is True and self.reply:
                    await self.flush(source="push_to_talk")
                    self.pending_interrupt_ack = self.awaiting_replacement = False
                return
            if message.get("active") is True:
                await self.flush(source="push_to_talk")
                try:
                    self.command("begin_audio", {})
                except asyncio.QueueFull:
                    self.recover("backlog")
            elif message.get("active") is False:
                try:
                    self.command("end_audio", {})
                except asyncio.QueueFull:
                    self.recover("backlog")
        elif (
            kind == "metrics"
            and self.last_turn
            and message.get("generation") == self.last_turn.generation
        ):
            measurements = {
                k: round(v, 2)
                for k, v in message.items()
                if k
                in (
                    "first_scheduled_ms",
                    "queue_depth_ms",
                    "flush_ms",
                    "playback_schedule_ms",
                    "playback_gap_ms",
                )
                and type(v) in (float, int)
                and 0 <= v <= 300000
                and math.isfinite(v)
            }
            telemetry.annotate(self.last_turn.trace_id, measurements)

    async def receive_audio(self, data):
        # Buffered WebSocket reads can complete without yielding to the writer.
        # Reserve a control slot and give a healthy writer time to drain a burst.
        # Keep every frame in order, including VAD quiet and push-to-talk audio.
        queue = self.queue
        threshold = queue.maxsize - 1
        if queue.qsize() >= threshold and self.accepting_audio():
            try:
                async with asyncio.timeout(INPUT_DRAIN_TIMEOUT):
                    while queue.qsize() >= threshold:
                        self.input_space.clear()
                        await self.input_space.wait()
                        if queue is not self.queue or not self.accepting_audio():
                            return
            except TimeoutError:
                # A queue get and the timeout may run in the same loop tick.
                if queue is not self.queue or not self.accepting_audio():
                    return
                if queue.qsize() >= threshold:
                    self.recover("backlog")
                    return
        self.audio(data)

    def accepting_audio(self):
        return (
            self.ready
            and not self.paused
            and not self.text_active
            and not self.stop.is_set()
            and not self.session.retired
        )

    def audio(self, data):
        if self.accepting_audio():
            try:
                self.command("audio", data)
            except asyncio.QueueFull:
                self.recover("backlog")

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
                (
                    name in ACCOUNT_READS | {"simulate_prepayment", "compare_payment"}
                    or (name == "review_charge" and _settled_read_only(self.session, reply, name))
                )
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
        reply.onset_fragment = b""
        self.timer_for(None)
        task = asyncio.create_task(self.tool(reply, call, refresh=refresh))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        reply.calls[call.id] = task

    def accepts_local_read(self):
        return (
            not self.session.pending_action_id
            and not self.paused
            and not self.text_active
            and not self.ticket
            and not self.ignore_output
        )

    def can_buffer(self):
        reply = self.reply
        return (
            self.ready
            and not self.rotate.is_set()
            and self.accepts_local_read()
            and (not reply or (reply.direct_read and reply.fetching_read))
        )

    def route_read(self, text: str) -> bool:
        """Commit only a complete read at the normal hands-free speech boundary."""
        reply = self.reply
        if (
            not self.ready
            or self.paused
            or self.text_active
            or self.rotate.is_set()
            or self.stop.is_set()
            or self.ignore_output
            or self.ticket
            or not reply
            or not self.session.current(reply.turn)
            or reply.ticket_readback
            or reply.calls
            or reply.selected_call_id
            or reply.customer
            or reply.input_done
            or reply.audio
            or reply.canceled
        ):
            return False
        selected = quick_read.select(self.session, text)
        if not selected:
            return False
        name, args = selected
        reply.customer = text
        reply.transcription_finished = True
        reply.final_input.set()
        self.finalize_input(reply)
        reply.direct_read = True
        reply.selected_call_id = "verified_read"
        self.launch(reply, FunctionCall(id=reply.selected_call_id, name=name, args=args))
        return True

    async def tool(self, reply: Reply, call, *, refresh=False):
        turn = reply.turn
        self.timer_for(None)
        try:
            if self.endpoint is not None:
                reply.timings.setdefault("endpoint_to_tool", elapsed_ms(self.endpoint))
            reply.reads.start(call.name)
            waiting = time.monotonic()
            # Live can request the last lookup before its ASR packet arrives.
            # Do not turn silence or a hesitation into an account answer.
            if (
                call.name in REQUIRES_TRANSCRIPT
                or reply.replacement
                or _unclear_fragment(reply.customer)
                or (call.name in ACCOUNT_READS and not reply.customer.strip())
            ):
                await self.verified_input(reply, call.name)
            # A provider-suggested amount is not a substitute for a final
            # transcript. Do not dispatch an empty read or ask twice.
            card_args = None
            if call.name == "review_charge" and reply.final_input.is_set():
                # A blank provider amount is ambiguous too. Require the same
                # complete customer selector as the local read path.
                selected = quick_read.select(self.session, reply.customer)
                if selected and selected[0] == "review_charge":
                    card_args = selected[1]
            if call.name == "review_charge" and card_args is None:
                reply.clarifying = True
                self.respond(reply, call, {"error": CLARIFICATION})
                if (
                    self.endpoint is not None
                    and self.ready
                    and not self.stop.is_set()
                    and self.reply is reply
                    and self.session.current(turn)
                    and not reply.replacement
                    and not self.ticket
                    and not self.session.pending_action_id
                ):
                    self.deliver(reply, CLARIFICATION, [CLARIFICATION_PCM])
                    self.finish(reply)
                return
            if (
                reply.clarifying
                or _unclear_fragment(reply.customer)
                or (call.name in ACCOUNT_READS and not reply.customer.strip())
            ):
                reply.clarifying = True
                self.respond(reply, call, {"error": CLARIFICATION})
                return
            if (
                call.name in tool_registry.ACTIONS | {"review_request"}
                and not reply.final_input.is_set()
            ):
                self.respond(reply, call, {"error": "Incomplete request. Ask for clarification."})
                return
            if reply.replacement and not refresh and not reply.direct_read:
                # An interrupted intent can return under a new ID before the
                # replacement transcript settles. Direct reads were already
                # selected from that final transcript and have no Live tool ID.
                intent = tool_registry.parse(self.session, reply.customer)[0]
                narrower = (intent == "simulate_prepayment" and call.name == "compare_payment") or (
                    intent == "clarify_currency" and call.name in AMOUNT_TOOLS
                )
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
            self.pending_interrupt_ack = False
            reply.timings["transcript_wait"] = elapsed_ms(waiting)
            async with self.tool_lock:
                if self.reply is not reply or not self.session.current(turn):
                    return
                watcher = asyncio.create_task(self.status(reply))
                try:
                    dispatch = time.monotonic()
                    name, args = call.name, card_args if card_args is not None else call.args or {}
                    if refresh and name in PROJECTION_READS:
                        # Re-parse only after transcript stability. Never infer an
                        # amount from history or promote a correction to an action.
                        parsed, args = tool_registry.parse(self.session, reply.customer)
                        if (
                            not reply.final_input.is_set()
                            or parsed not in PROJECTION_READS
                            or not USD.search(reply.customer)
                            or (amount(reply.customer) or 0) <= 0
                        ):
                            name, args = "clarify_currency", {}
                        else:
                            name = parsed
                    # Only the customer can add a rate explanation to a projection.
                    # Both tools share the same amount and strategy validation.
                    if name == "compare_payment" and reply.final_input.is_set():
                        intent, _ = tool_registry.parse(self.session, reply.customer)
                        if intent == "simulate_prepayment":
                            name = intent
                    reply.fetching_read = (name in ACCOUNT_READS or reply.direct_read) and not refresh
                    with reply.reads.bind():
                        events = await orchestrator.execute(
                            self.session,
                            turn,
                            reply.customer
                            if reply.final_input.is_set() or call.name not in AMOUNT_TOOLS
                            else "",
                            tool_name=name,
                            arguments=args,
                            channel="voice",
                        )
                    reply.timings["dispatch"] = elapsed_ms(dispatch)
                finally:
                    reply.fetching_read = False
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
                        if event.get("ask_usd"):
                            # Show the trusted answer immediately. Only the short
                            # question can be spoken, even on a mixed bill inquiry.
                            self.emit(reply, "delta", text=event["text"])
                            reply.usd_audio = bytearray()
                reply.verified_text = result.get("answer", "")
                if reply.usd_audio is not None:
                    result = {"answer": USD_READBACK}
                reply.verified_read = (
                    (
                        name in ACCOUNT_READS | PROJECTION_READS
                        or (name == "review_charge" and (refresh or reply.direct_read))
                    )
                    and bool(result.get("calculations"))
                    and not result.get("pending_action")
                )
                if reply.direct_read:
                    # Use the same Live connection and real, freshly generated
                    # audio. No tool round trip or pre-recorded answer.
                    line = quick_read.readback(result.get("answer", ""), reply.evidence)
                    if not line:
                        self.text_fallback(reply)
                        return
                    self.command(
                        "readback",
                        [
                            content(
                                "user",
                                "Server readback. Speak only this verified answer now: " + line,
                            )
                        ],
                        turn.generation,
                    )
                elif refresh:
                    # No provider function ID exists. Discard the entire
                    # unsupported answer before requesting one fresh readback.
                    discard_started = time.monotonic()
                    try:
                        await asyncio.wait_for(
                            reply.discarded_turn.wait(), min(DISCARD_GRACE, ANSWER_TIMEOUT)
                        )
                    except TimeoutError:
                        # Don't wait for Live to finish *playing* an answer we
                        # threw away. A new upstream receives only the verified read.
                        if self.recover_read(reply, discard_started=discard_started):
                            return
                        await asyncio.wait_for(
                            reply.discarded_turn.wait(), max(0, ANSWER_TIMEOUT - DISCARD_GRACE)
                        )
                    if self.reply is reply and self.session.current(turn):
                        text = (
                            telemetry.redact(result.get("answer", ""))
                            or "I couldn't verify this answer."
                        )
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
            if reply.direct_read:
                self.recover("stalled")
            elif refresh:
                self.recover("stalled")
            else:
                self.respond(
                    reply, call, {"error": "Unable to check this request. Ask the customer to retry."}
                )
        finally:
            reply.calls.pop(call.id, None)
            if self.reply is reply and self.ready:
                self.timer_for(reply)

    def respond(self, reply, call, response):
        if self.reply is reply and self.session.current(reply.turn) and call.id not in reply.canceled:
            self.command(
                "result", {"id": call.id, "name": call.name, "response": response}, reply.turn.generation
            )

    def finish(self, reply):
        self.cancel_first_speech(reply)
        reply.reads.close()
        # Late native input, tool calls or duplicate output after a card
        # endpoint cannot create a second turn without microphone activity.
        if self.endpoint is not None and self.session.workflow_id == "credit_cards":
            self.card_answered = True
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
            text_only=not reply.audio,
            voice_ms=reply.timings,
            voice_route="verified_read" if reply.direct_read else "native",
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
            # Live warns before the transport closes. A forced reconnect now
            # flushes queued PCM, and rotating at turn_complete can lose the
            # caller's next utterance. Leave the existing watchdog and actual
            # disconnect recovery in charge while a turn is in flight.
            if not (
                self.reply
                or self.endpoint is not None
                or (self.input_adapter and self.input_adapter.active)
                or msg.server_content
                or msg.tool_call
            ):
                self.recover("go_away")
                return
            remaining = msg.go_away.time_left or ""
            if self.reply and re.fullmatch(r"[0-9]{1,6}(?:[.][0-9]{1,9})?s", remaining):
                self.reply.timings["go_away_remaining"] = round(float(remaining[:-1]) * 1000, 2)
            log.info("voice go_away deferred playing=%s", bool(self.reply and self.reply.audio))
        sc = msg.server_content
        if self.card_answered and not self.reply:
            if self.draining_clarification and sc and sc.turn_complete:
                self.ignore_output = self.draining_clarification = False
            return
        if msg.tool_call_cancellation and self.reply:
            for cid in msg.tool_call_cancellation.ids or []:
                self.reply.canceled.add(cid)
                if task := self.reply.calls.pop(cid, None):
                    # A task cancelled before its first step never runs its
                    # finally block. Restore the deadline even in that race.
                    task.cancel()
                    self.timer_for(self.reply)
        if sc and sc.interrupted:
            if self.pending_interrupt_ack:
                # We already retired this lookup on activity_start. A late
                # acknowledgement must not erase the replacement transcript.
                self.pending_interrupt_ack = False
            else:
                await self.flush(source="provider")
        if self.paused or self.text_active or self.session.retired or not self.ready:
            return
        inp = sc.input_transcription if sc else None
        if self.ignore_output and not (inp and inp.text):
            # Only the discarded clarification may release its own gate at
            # turn_complete. After an interrupt we still require new input.
            if self.draining_clarification and sc and sc.turn_complete:
                self.ignore_output = self.draining_clarification = False
            return
        if inp and inp.text:
            self.ignore_output = False
        if not self.reply and not (
            inp or msg.tool_call or (sc and (sc.model_turn or sc.output_transcription))
        ):
            return
        reply = self.reply or await self.begin()
        if not self.session.current(reply.turn):
            return
        if inp and not reply.input_done:
            reply.transcription_finished = inp.finished
            if inp.text:
                if not reply.customer and not reply.input_done and not _unclear_fragment(inp.text):
                    reply.reads.start()
                reply.last_transcript = time.monotonic()
                reply.customer += inp.text
                if not inp.finished:
                    self.timer_for(reply)
                self.emit(reply, "transcript_partial", role="customer", text=reply.customer)
            if inp.finished and not reply.final_input.is_set():
                reply.final_input.set()
                self.finalize_input(reply)
        if self.session.pending_action_id and (
            (inp and inp.finished) or (sc and sc.turn_complete and reply.transcription_finished is None)
        ):
            await orchestrator.withdraw_review(self.session, reply.turn, reply.customer)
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
                if (
                    reply.direct_read
                    or reply.discarded_turn
                    or reply.silent_retried
                    or reply.ticket_readback
                ):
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
        # Blocking tools own the answer. Do not play a speculative preamble or
        # start the speech clock while an account lookup is still in flight.
        if reply.selected_call_id in reply.canceled:
            return
        if reply.calls and not reply.discarded_turn:
            return
        # An empty Live prelude can precede the tool call. Filter it before
        # deciding whether the model skipped its lookup. Preserve every byte
        # of silence *within* an answer, including pauses in the same packet.
        chunks = []
        if sc.model_turn:
            for part in sc.model_turn.parts or []:
                blob = part.inline_data
                if not blob or not blob.data or not (blob.mime_type or "").startswith("audio/pcm"):
                    continue
                pcm = blob.data if reply.audio or chunks else _audio_onset(reply, blob.data)
                if pcm:
                    chunks.append(pcm)
        output = sc.output_transcription and sc.output_transcription.text
        # A brief misrecognition can prime Live to change languages or resume
        # a previous lookup. Replace the entire utterance, including PCM that
        # arrives before its output transcript. Never finalize a partial "Um"
        # while the caller can still complete their actual question.
        if (
            not reply.audio
            and not reply.verified_text
            and not reply.ticket_readback
            and _unclear_fragment(reply.customer)
            and (chunks or output or sc.turn_complete)
        ):
            if reply.transcription_finished is False and not sc.turn_complete:
                return
            reply.clarifying = True
        # A native card reply can arrive without a lookup. Never let it claim
        # a transaction status or a submitted dispute. Accept only the same
        # complete read-only selectors allowed by the hands-free recognizer.
        if (
            self.session.workflow_id == "credit_cards"
            and not reply.selected_call_id
            and not reply.discarded_turn
            and not reply.ticket_readback
            and not reply.verified_text
            and not reply.clarifying
            and not reply.audio
            and (chunks or output or sc.turn_complete)
        ):
            if not reply.final_input.is_set():
                # Suppress early PCM while a late transcript or tool may arrive.
                # Explicit interim input can never qualify as a settled read.
                if (
                    reply.transcription_finished is None
                    and reply.last_transcript is not None
                    and time.monotonic() - reply.last_transcript >= TRANSCRIPT_TIMEOUT
                ):
                    reply.final_input.set()
                    self.finalize_input(reply)
                elif not sc.turn_complete:
                    return
            selected = quick_read.select(self.session, reply.customer)
            if (
                reply.final_input.is_set()
                and not reply.canceled
                and selected
                and selected[0] == "review_charge"
            ):
                reply.discarded_turn = asyncio.Event()
                self.launch(
                    reply,
                    FunctionCall(id="local_refresh", name="review_charge", args=selected[1]),
                    refresh=True,
                )
            else:
                reply.clarifying = True
        if reply.clarifying:
            chunks, output = [CLARIFICATION_PCM], CLARIFICATION
        # Live occasionally reuses a prior answer without calling a tool.
        # Only recover an unambiguous read or a currency clarification. Neither
        # may use an inferred amount, execute an action or replay a proposal.
        if (
            not reply.discarded_turn
            and not reply.clarifying
            and not reply.calls
            and not reply.verified_text
            and not reply.audio
            and reply.customer
            and not reply.canceled
            and (not reply.replacement or reply.final_input.is_set())
            and (output or chunks)
        ):
            name, _ = tool_registry.parse(self.session, reply.customer)
            projection = name in PROJECTION_READS and (amount(reply.customer) or 0) > 0
            if name in ACCOUNT_READS or name == "clarify_currency" or projection:
                if not projection:
                    self.finalize_input(reply)
                reply.discarded_turn = asyncio.Event()
                self.launch(reply, FunctionCall(id="local_refresh", name=name, args={}), refresh=True)
        if reply.discarded_turn and not reply.discarded_turn.is_set():
            if sc.turn_complete:
                reply.discarded_turn.set()
            return
        if reply.usd_audio is not None:
            # A post-tool model reply can still invent a conversion. Hold this
            # short utterance until its transcript matches the approved question.
            if reply.audio:
                chunks, output = [], None
            else:
                reply.assistant += output or ""
                output = None
                for chunk in chunks:
                    if len(reply.usd_audio) <= MAX_QUESTION_BYTES:
                        reply.usd_audio.extend(chunk[: MAX_QUESTION_BYTES + 1 - len(reply.usd_audio)])
                valid = 0 < len(reply.usd_audio) <= MAX_QUESTION_BYTES and _usd_question(reply.assistant)
                if not (sc.turn_complete or (sc.generation_complete and valid)):
                    return
                if not valid:
                    self.text_fallback(reply)
                    await self.readback()
                    return
                chunks = [bytes(reply.usd_audio)]
                reply.usd_audio.clear()
        self.deliver(reply, output, chunks)
        if reply.clarifying:
            # Our local clip is complete. Do not keep capture closed for the
            # duration of Live's discarded speech or arm a stall watchdog.
            # Ignore its remaining output until its boundary or fresh input.
            self.finish(reply)
            self.ignore_output = self.draining_clarification = not sc.turn_complete
            await self.readback()
            return
        if sc.generation_complete and reply.audio and not (reply.generation_done or sc.turn_complete):
            self.emit(reply, "audio_end")
            reply.generation_done = True
            self.timer_for(reply)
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
                self.retry_verified(reply)
            else:
                self.recover("silent")

    def deliver(self, reply: Reply, output: str | None, chunks: list[bytes]):
        if output:
            self.finalize_input(reply)
            self.timer_for(reply)
            # A first transcript near the deadline is evidence of generation.
            # Give it one bounded grace period to deliver the paired PCM.
            if not reply.assistant and reply.first_speech_timer and reply.result_sent is not None:
                remaining = reply.first_speech_timer.when() - asyncio.get_running_loop().time()
                if remaining < TRANSCRIPT_AUDIO_GRACE:
                    self.cancel_first_speech(reply)
                    reply.first_speech_timer = asyncio.get_running_loop().call_later(
                        TRANSCRIPT_AUDIO_GRACE, self.recover_read, reply
                    )
            reply.assistant += output
            self.emit(reply, "transcript_partial", role="assistant", text=reply.assistant)
        for pcm in chunks:
            self.finalize_input(reply)
            if not reply.audio:
                self.cancel_first_speech(reply)
                self.recovered_silence = False
                self.stable = True
                reply.audio = True
                if self.endpoint is not None:
                    reply.timings["endpoint_to_pcm"] = elapsed_ms(self.endpoint)
                if reply.result_sent is not None:
                    reply.timings["result_to_pcm"] = elapsed_ms(reply.result_sent)
                self.emit(reply, "audio_start")
            self.timer_for(reply)
            # Mono 24 kHz PCM16. Track the remaining queue, not cumulative
            # duration, so a slow stream gets no extra watchdog allowance.
            now = time.monotonic()
            if reply.playout_until:
                reply.timings["upstream_gap"] = max(
                    reply.timings.get("upstream_gap", 0), round((now - reply.playout_until) * 1000, 2)
                )
            reply.playout_until = max(reply.playout_until, now) + len(pcm) / 48000
            self.browser.emit(pcm, reply.turn.generation)

    def retry_verified(self, reply: Reply, *, reconnected=False):
        self.cancel_first_speech(reply)
        reply.retry_deadline = time.monotonic() + RETRY_SPEECH_TIMEOUT
        reply.onset_fragment = b""
        reply.silent_retried = True
        reply.assistant = ""
        key = "stalled_readback_retried" if reconnected else "silent_audio_retried"
        telemetry.annotate(reply.turn.trace_id, {key: True})
        text = telemetry.redact(reply.verified_text) or "I couldn't verify this answer."
        try:
            self.command(
                "readback",
                [
                    content(
                        "user",
                        "Speak this verified answer now in one short sentence "
                        "without calling a tool: " + text,
                    )
                ],
                reply.turn.generation,
            )
            self.timer_for(reply)
        except asyncio.QueueFull:
            self.recover("backlog")

    @staticmethod
    def cancel_first_speech(reply: Reply):
        if reply.first_speech_timer:
            reply.first_speech_timer.cancel()
            reply.first_speech_timer = None

    def can_restore(self, reply: Reply, *, refresh=False) -> bool:
        if refresh:
            # Only the one refresh task can rotate while waiting on an
            # untrusted response. It returns before the stream can restart.
            if (
                not reply.discarded_turn
                or reply.discarded_turn.is_set()
                or set(reply.calls) != {"local_refresh"}
            ):
                return False
        elif reply.calls or (reply.discarded_turn and not reply.fresh_readback):
            return False
        elif reply.result_sent is None and not reply.fresh_readback:
            return False
        return (
            self.reply is reply
            and self.session.current(reply.turn)
            and reply.verified_read
            and bool(reply.verified_text)
            and not (reply.audio or reply.canceled or reply.silent_retried or reply.new_speech)
            and not (reply.ticket_readback or self.session.pending_action_id or self.ticket)
            and reply.usd_audio is None
            and not (self.paused or self.text_active or self.stop.is_set())
        )

    def recover_read(self, reply: Reply, *, discard_started: float | None = None) -> bool:
        # Reuse the existing single-stream watchdog before the 8 s hard
        # deadline. Leave the main stream alone if preview quota is tight.
        if (
            not self.ready
            or self.early_recovery_used
            or self.recovered_silence
            or not self.can_restore(reply, refresh=discard_started is not None)
        ):
            return False
        if not self.session.voice_budget.available() or not preview_limits.voice.available(
            reserve=preview_limits.MAX_CALLS
        ):
            return False
        self.early_recovery_used = True
        reply.fresh_readback = True
        if discard_started is not None:
            reply.timings["discard_wait"] = elapsed_ms(discard_started)
        else:
            reply.timings["result_to_recovery"] = elapsed_ms(reply.result_sent)
        self.timer_for(None)
        self.recover("stalled")
        return True

    def text_fallback(self, reply: Reply):
        if self.reply is reply and self.session.current(reply.turn):
            reply.assistant = reply.verified_text
            telemetry.annotate(reply.turn.trace_id, {"voice_text_fallback": True})
            self.finish(reply)

    async def retire_stream(self, stack: AsyncExitStack):
        # Both upstream pumps have stopped. Don't block the browser or the
        # next handshake on the old socket's close negotiation.
        try:
            async with asyncio.timeout(1):
                await stack.aclose()
        except Exception as exc:  # noqa: BLE001 - SDK cleanup must not fail the new stream.
            log.warning("voice stream cleanup: %s", type(exc).__name__)

    async def writer(self, provider: Provider):
        self.input_adapter = None
        if isinstance(provider, gemini_live.GeminiLive) and provider.recognize:
            self.input_adapter = provider
            provider.can_buffer = self.can_buffer
            provider.route_read = self.route_read
        while True:
            # Muting or losing the input track can stop frames mid-utterance.
            if getattr(provider, "active", False):
                try:
                    command = await asyncio.wait_for(self.queue.get(), 0.8)
                except TimeoutError:
                    command = Command("end_audio", {})
            else:
                command = await self.queue.get()
            self.input_space.set()
            if command.generation is not None and command.generation != self.session.generation:
                continue
            if command.kind == "result" and self.reply and command.data["id"] in self.reply.canceled:
                continue
            was_active = getattr(provider, "active", False)
            was_manual = getattr(provider, "manual", False)
            async with asyncio.timeout(5):
                await provider.send(command)
            ended = was_active and not provider.active
            if ended:
                self.endpoint = time.monotonic()
            elif not was_active and getattr(provider, "active", False):
                self.card_answered = False
                self.endpoint = None
                # An unfinished utterance can already have a speculative reply.
                # Pausing in an amount does not make its continuation a new turn.
                if self.reply and (
                    self.reply.input_done
                    or self.reply.result_sent is not None
                    or self.reply.discarded_turn
                ):
                    self.reply.new_speech = True
                    if self.reply.retry_deadline is not None:
                        self.reply.retry_deadline = None
                        self.timer_for(self.reply)
                    self.cancel_first_speech(self.reply)
                # A button press retired its previous turn in control().
                # The corresponding begin_audio belongs to that same press.
                if command.kind != "begin_audio":
                    self.pending_interrupt_ack = False
                # Cancel a pending read on confirmed speech. Commands, approvals
                # and playback keep the provider's interruption boundary.
                if command.kind == "audio" and self.reply and self.reply.fetching_read:
                    local_only = self.reply.direct_read
                    await self.flush(source="speech")
                    if local_only:
                        # The interrupted lookup hadn't reached Gemini. No
                        # provider acknowledgement or stale audio can arrive.
                        self.pending_interrupt_ack = self.ignore_output = False
            explicit_end = ended and (was_manual or self.awaiting_replacement)
            if (ended or getattr(provider, "preparing", False)) and (
                not self.reply
                and self.ready
                and not self.paused
                and not self.text_active
                and (not self.ignore_output or explicit_end)
                and not self.session.lock.locked()
            ):
                # Prefetch immutable or version-checked reads during a pause. The actual
                # end event, not this hint, starts the response deadline.
                # A button release or replacement endpoint also starts a
                # bounded wait if the provider never sends a transcript.
                # Keep suppressing late provider output until fresh input arrives.
                waiting_for_input = self.ignore_output
                reply = await self.begin()
                self.ignore_output = waiting_for_input
                reply.reads.start()
            if (
                command.kind == "audio"
                and self.input_adapter
                and self.reply
                and not self.reply.input_done
                and not self.reply.calls
                and (lead := self.input_adapter.prediction_lead)
            ):
                self.reply.reads.refresh_expiring(lead)
            if ended and self.reply:
                self.timer_for(self.reply)
            if (
                command.kind in {"result", "readback"}
                and self.reply
                and self.reply.turn.generation == command.generation
            ):
                if (command.kind == "result" and command.data["id"] == self.reply.selected_call_id) or (
                    command.kind == "readback"
                    and self.reply.direct_read
                    and self.reply.result_sent is None
                ):
                    reply = self.reply
                    reply.result_sent = time.monotonic()
                    if self.can_restore(reply) and not self.early_recovery_used:
                        reply.first_speech_timer = asyncio.get_running_loop().call_later(
                            FIRST_SPEECH_TIMEOUT, self.recover_read, reply
                        )

    async def receiver(self, provider: Provider):
        async for msg in provider.messages():
            if self.rotate.is_set():
                break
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
        restoring: Reply | None = None
        while not self.stop.is_set() and not self.session.retired:
            # Charge each provider attempt, including reconnects on a held socket.
            reserve = preview_limits.MAX_CALLS if restoring and restoring.fresh_readback else 0
            if not preview_limits.start_voice(self.session.voice_budget, reserve=reserve):
                if restoring:
                    self.text_fallback(restoring)
                reason = "capacity"
                break
            using_handle = bool(resume)
            self.stable = False
            self.rotate.clear()
            self.reason = ""
            self.endpoint = None
            self.queue = asyncio.Queue(64)
            setup = False
            transient_setup = False
            code = None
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
                    if restoring and self.reply is restoring and not self.can_restore(restoring):
                        # A ticket, review or newer turn arrived during setup.
                        # Complete the current verified read as text or retire
                        # just the obsolete generation before admitting input.
                        if self.session.current(restoring.turn) and not (
                            restoring.canceled or self.paused or self.text_active or self.stop.is_set()
                        ):
                            self.text_fallback(restoring)
                        else:
                            await self.flush(source="superseded")
                    if not resume:
                        self.pending_interrupt_ack = self.awaiting_replacement = False
                    self.ready = setup = True
                    self.handle = None
                    self.ignore_output = bool(resume)
                    ready = {"type": "ready"}
                    if restoring and self.can_restore(restoring):
                        ready["preserve_generation"] = restoring.turn.generation
                        # exchange() cancelled and joined both old pumps. No
                        # packet from the discarded turn can reach this reply.
                        if restoring.discarded_turn:
                            restoring.discarded_turn.set()
                        self.retry_verified(restoring, reconnected=True)
                    restoring = None
                    self.browser.emit(ready)
                    try:
                        await self.readback()
                        await self.exchange(provider)
                    finally:
                        # A resumed handle must suppress output until a native
                        # transcript arrives. For an idle local reader, rebuild
                        # from verified session context on the same reconnect
                        # instead, so the first read can use local recognition.
                        if (
                            self.input_adapter
                            and not self.input_adapter.active
                            and not self.reply
                            and self.endpoint is None
                            and not self.awaiting_replacement
                            and self.accepts_local_read()
                        ):
                            self.handle = None
                        self.input_adapter = None
                        self.ready = False
                        cleanup = asyncio.create_task(self.retire_stream(stack.pop_all()))
                        self.tasks.add(cleanup)
                        cleanup.add_done_callback(self.tasks.discard)
            except TimeoutError:
                self.reason = "timeout"
                transient_setup = not setup
            except Exception as exc:  # noqa: BLE001 - SDK and upstream transport fail with heterogeneous errors.
                self.reason = "disconnect" if setup else ("invalid_handle" if resume else "setup")
                # Exception messages may contain provider URLs or customer content.
                code = getattr(getattr(exc, "rcvd", None), "code", None)
                transient_setup = not setup and (
                    isinstance(exc, OSError) or code in (1006, 1011, 1012, 1013)
                )
                log.warning(
                    "voice %s failure: %s code=%s",
                    self.reason,
                    type(exc).__name__,
                    int(code) if isinstance(code, int) else "-",
                )
            finally:
                self.ready = False
            if self.stop.is_set() or self.session.retired:
                return
            reason = self.reason or "disconnect"
            if self.last_turn:
                telemetry.annotate(self.last_turn.trace_id, {"recovery_reason": reason})
            if restoring:
                # Setup failed. Preserve the answer even if the replacement
                # transport never reaches ready.
                self.text_fallback(restoring)
                break
            # A provider can disconnect after receiving the tool result and
            # before sending any speech. Never resume an unfinished tool or
            # carry a local stop, approval, partial answer or new input across.
            lost_read = (
                setup
                and reason == "disconnect"
                and not self.rotate.is_set()
                and not self.recovered_silence
                and self.reply is not None
                and self.can_restore(self.reply)
            )
            if (reason in ("stalled", "silent") or lost_read) and self.reply:
                if self.reply.audio:
                    # Never mark an incomplete spoken answer as a successful turn.
                    await self.flush(source="audio_stall")
                elif lost_read or (
                    reason == "stalled" and not self.recovered_silence and self.can_restore(self.reply)
                ):
                    # The provider accepted the result but sent neither PCM nor
                    # a turn boundary. Carry only that verified read forward.
                    restoring = self.reply
                    self.cancel_first_speech(restoring)
                    self.timer_for(None)
                    self.handle = resume = None
                    attempted = self.recovered_silence = True
                    self.browser.emit(
                        {
                            "type": "status",
                            "dependency": "voice",
                            "phase": "reconnecting",
                            "preserve_generation": restoring.turn.generation,
                        }
                    )
                    continue
                elif self.reply.verified_text and not self.reply.calls:
                    self.text_fallback(self.reply)
                if self.recovered_silence:
                    break
                self.recovered_silence = True
            elif self.reply and self.reply.silent_retried and not self.reply.audio:
                self.text_fallback(self.reply)
            # A ready handshake followed by an immediate drop is still part
            # of this recovery chain. Never spin on a failing fresh setup.
            if setup and (self.stable or time.monotonic() - connected >= SETUP_TIMEOUT):
                attempted = False
            resume = (
                self.handle
                if setup and not attempted and not self.reply and reason in ("go_away", "disconnect")
                else None
            )
            await self.flush(cause=reason)
            # An initial transport failure can recover before any audio is sent.
            # Don't retry setup rejections such as unsupported model options.
            if (attempted or (not setup and not transient_setup)) and not using_handle:
                break
            attempted = True
            self.browser.emit({"type": "status", "dependency": "voice", "phase": "reconnecting"})
        else:
            return  # A call ended locally before setup has no connection error.
        if reason == "capacity":
            message = "The preview has reached its hourly voice limit. Continue in text."
        elif reason in ("stalled", "silent"):
            message = "Voice stopped responding. Continue in text or retry the call."
        elif reason == "timeout":
            message = "The voice service timed out. Continue in text or retry the call."
        elif reason == "setup" and code in (1007, 1008):
            message = "The voice service rejected this setup. Continue in text while the host checks it."
        elif reason == "setup":
            message = "Could not connect to the voice service. Continue in text or retry the call."
        else:
            message = "Voice connection lost. Continue in text or retry the call."
        self.browser.emit(
            {
                "type": "error",
                "scope": "connection",
                "retryable": reason != "capacity",
                "message": message,
            }
        )
        with suppress(TimeoutError):
            await asyncio.wait_for(self.browser.queue.join(), 1)

    async def close(self):
        self.stop.set()
        await self.flush()
        await asyncio.gather(*self.tasks, return_exceptions=True)
