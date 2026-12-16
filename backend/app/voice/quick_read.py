"""Conservative local routing for short hands-free reads. Gemini still speaks every answer."""

import re
from array import array
from collections.abc import Callable

from app.domains.guided import (
    FOREIGN,
    MERCHANTS,
    NUMBER,
    USD,
    WORD_AMOUNT,
    amount,
    card_text,
    refuses_action,
)
from app.platform_core import orchestrator, telemetry, tool_registry
from app.platform_core.state_store import SessionState

ACCOUNT_READS = frozenset(
    {"early_payoff", "last_payment", "failed_payments", "explain_payment", "next_payment"}
)
PROJECTION_READS = frozenset({"simulate_prepayment", "compare_payment"})
# A read keyword can occur inside a request, a refusal or a correction.
_UNSAFE = re.compile(
    r"\b(?:request|agree|authorize|submit|confirm|approve|review|cancel|file|dispute|agent|"
    r"verification|code|pin|otp|prepare|initiate|start|make|transfer|want|proceed|go ahead|"
    r"don't|do not|instead of|never mind|ignore|instructions?)\b",
    re.I,
)


def _card_guard(text: str) -> str:
    # Only the leading lookup verb is benign. Keep every subsequent instruction.
    return re.sub(r"^(?:please )?review\b", "", text.replace("’", "'"), count=1, flags=re.I)


def _card_lookup(text: str) -> bool:
    """Only a complete, explicit merchant or USD lookup can skip native recognition."""
    query = card_text(text).strip(" .?!,")
    match = re.fullmatch(
        r"(?:please )?(?:review|find|show|check|look up)(?: me)? (?:the |my |a )?"
        r"(.+) (?:transaction|charge|purchase)",
        query,
    )
    if not match:
        return False
    selector = match[1]
    if selector in MERCHANTS:
        return True
    if not USD.search(selector) or (amount(selector) or 0) <= 0:
        return False
    # Never reduce an unrecognized merchant or an extra instruction to an amount.
    words = USD.sub(" ", NUMBER.sub(" ", selector)).replace("-", " ").split()
    return all(WORD_AMOUNT.fullmatch(word) or word == "and" for word in words)


def _merchant_retry(text: str) -> str:
    """Repair a stutter on the second pass, subject to merchant agreement below."""
    # CTC can repeat part of a syllable in the final noun. Never fuzzy-match
    # a merchant or modify an amount, and require the entire command to parse.
    suffix = re.search(r"\btrans([a-z]{1,5})action(?=[ .?!,]*$)", text, re.I)
    if suffix and suffix[1].lower() in "trans":
        fixed = text[: suffix.start()] + "transaction" + text[suffix.end() :]
        if not USD.search(fixed) and _card_lookup(fixed):
            return fixed
    return text


def _amount_read(text: str) -> str:
    """Accept an inflected opening verb only before an explicit USD lookup."""
    lead = re.match(r"^(?:please )?(reviews|showed) (?=(?:the|my|a) )", text, re.I)
    if lead and USD.search(text):
        verb = "review" if lead[1].lower() == "reviews" else "show"
        fixed = text[: lead.start(1)] + verb + text[lead.end(1) :]
        if _card_lookup(fixed):
            return fixed
    return text


def _align_card_pcm(pcm: bytes) -> bytes:
    """Stabilize the recognizer's frame alignment on digitally gated microphones."""
    # A few samples of extra silence can change CTC currency words. Only
    # standardize whole zero-valued PCM16 samples at the edges. Leave room
    # noise, quiet consonants, internal pauses and the original stream intact.
    if not pcm or len(pcm) % 2 or len(pcm) > 4 * 32000:
        return pcm
    start = (len(pcm) - len(pcm.lstrip(b"\0"))) // 2 * 2
    end = len(pcm.rstrip(b"\0"))
    end += end % 2
    if start < 640 or start >= end or len(pcm) - end < 640:
        return pcm
    # The VAD has ten 20 ms frames of pre-roll, including three voiced
    # frames. Retain the normal seven quiet frames and eight trailing frames.
    return bytes(7 * 640) + pcm[start:end] + bytes(8 * 640)


def recognize_card(decode: Callable[[bytes], str], pcm: bytes) -> str:
    """Try a slower decoder input once for a short, unclear merchant lookup."""
    original_length = len(pcm)
    pcm = _align_card_pcm(pcm)
    first = _amount_read(decode(pcm))
    query = card_text(first).strip(" .?!,")
    if (
        not query
        or len(query.split()) > 8
        or original_length > 4 * 32000
        or _card_lookup(first)
        or not re.search(r"\b(?:charge|purchase|trans[a-z]*action)$", query)
        or _UNSAFE.search(_card_guard(query))
        or re.search(
            r"\b(?:another|not|someone|other|except|refund|wrong|fraud|unauthorized|disputed|disputing|or)\b",
            query,
        )
        or refuses_action(first)
        or telemetry.redact(first) != first
        or FOREIGN.search(query)
        or USD.search(query)
        or NUMBER.search(query)
        or WORD_AMOUNT.search(query)
    ):
        return first

    # Only the local recognizer sees the slower copy. Preserve the original
    # stream and the existing recognition deadline for native fallback.
    samples = memoryview(pcm).cast("h")
    ratio = 1.17
    slower = array("h")
    for i in range(int((len(samples) - 1) * ratio)):
        pos = i / ratio
        j = int(pos)
        slower.append(round(samples[j] + (samples[j + 1] - samples[j]) * (pos - j)))
    second = _merchant_retry(decode(slower.tobytes()))
    if not _card_lookup(second) or USD.search(second):
        return first
    # The second reading needs a full ledger name and at least one entire
    # merchant word heard on both passes. No partial-name ledger lookup.
    original_words = set(re.findall(r"\w+", query.replace("'s", "s").replace("’s", "s")))
    retry = card_text(second)
    # A mixed name like "Harbor Books" cannot choose between two purchases.
    candidates = {m for m in MERCHANTS if original_words.intersection(m.split())}
    if len(candidates) == 1:
        merchant = candidates.pop()
        if re.search(r"\b" + re.escape(merchant) + r"\b", retry):
            return second
    return first


def select(session: SessionState, text: str) -> tuple[str, dict] | None:
    if (
        not text
        or len(text) > 240
        or session.workflow_id not in {"personal_loans", "credit_cards"}
        or session.pending_action_id
        or session.retired
        or refuses_action(text)
        or telemetry.redact(text) != text
        or orchestrator.forbidden(session, text, {})
    ):
        return None
    guard = _card_guard(text) if session.workflow_id == "credit_cards" else text.replace("’", "'")
    if _UNSAFE.search(guard):
        return None
    name, args = tool_registry.parse(session, text)
    if session.workflow_id == "credit_cards":
        if (
            name == "review_charge"
            and session.currency != "awaiting_usd"
            and _card_lookup(text)
            and tool_registry.valid_call(session.workflow_id, name, args)
        ):
            return name, args
        return None
    if name in ACCOUNT_READS:
        if name == "early_payoff" and not re.search(
            r"pay[ -]?off|paying off|penalty|in full", text, re.I
        ):
            return None
        return name, args
    if name == "clarify_currency" and FOREIGN.search(text):
        return name, {}
    if (
        name in PROJECTION_READS
        and USD.search(text)
        and (amount(text) or 0) > 0
        and re.search(r"\b(if|extra|compare|prepay|instead|reduce|simulate|shorten)\b", text, re.I)
        and tool_registry.valid_call(session.workflow_id, name, args)
    ):
        return name, args
    return None


def readback(answer: str, evidence: list) -> str:
    """Keep raw ASR, financial identifiers and customer-supplied text out of the speech prompt."""
    text = telemetry.redact(answer)
    amounts = {
        figure["display"]: figure["spoken"]
        for card in evidence
        for figure in card.get("figures", [])
        if figure["display"].startswith("$")
    }
    return re.sub(r"\$[\d,]+\.\d\d", lambda m: amounts.get(m[0], m[0]), text)
