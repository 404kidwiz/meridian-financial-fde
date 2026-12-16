"""Small deterministic parser. The message, never a provider, supplies the amount."""

import re
from decimal import Decimal

from app.mock_enterprise.seed import CARDS, PROFILES
from .evidence import SMALL, TENS, words

TRANSACTION_ID = re.compile(r"\bTXN-CC-\d+\b", re.I)
MERCHANTS = {t["merchant"].casefold() for c in CARDS.values() for t in c["transactions"]}
# Numeric dates with ambiguous day/month order must be clarified.
CARD_DATE = re.compile(
    r"\b(?:(?P<iso>\d{4}-\d{2}-\d{2})|"
    r"(?P<month>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.? "
    r"(?P<day>\d{1,2})(?:st|nd|rd|th)?(?:,? (?P<year>\d{4}))?)\b",
    re.I,
)


def card_text(text: str) -> str:
    """Accept common spoken and accented spellings without partial merchant matches."""
    return re.sub(r"\bnorth ?line caf[eé]\b", "northline cafe", text.casefold())


# Keep currency checks shared by guided text, provider tools and voice. Codes
# that are common English words require uppercase next to an amount.
CURRENCY_CODES = (
    "aed afn amd ang aoa ars awg azn bam bbd bdt bgn bhd bif bmd bnd bob bov brl bsd btn bwp byn bzd "
    "cdf che chf chw clf clp cny cop cou crc cup cve czk djf dkk dop dzd egp ern etb fjd fkp gel ghs gip "
    "gmd gnf gtq gyd hnl htg huf idr ils iqd irr isk jmd jod jpy kes kgs khr kmf kpw krw kwd kyd kzt lak "
    "lbp lkr lrd lsl lyd mdl mga mkd mmk mnt mop mru mur mvr mwk mxv myr mzn nad ngn nio nok npr omr pab "
    "pen pgk pkr pln pyg qar ron rsd rub rwf sar sbd scr sdg sek shp sle sll sos srd ssp stn svc syp szl "
    "thb tjs tmt tnd ttd twd tzs uah ugx uyi uyu uyw uzs ves vnd vuv wst xaf xcd xcg xof xpf yer zar zmw zwg"
)
FOREIGN = re.compile(
    r"₩|₽|₺|₦|₫|฿|₪|₱|₴|₡|₲|₸|₿|৳|﷼|(?:\b|(?<=\d))(?:"
    + "|".join(CURRENCY_CODES.split())
    + r"|yuan|rmb|renminbi|won(?!['’]t)|reais|reals|francs?|dirhams?|riyals?|dinars?|rubles?|rand|baht|lira|"
    r"taka|rupiah|naira|shillings?|shekels?|dong|ringgit|kroner?|kronor|bitcoin|btc|eth)(?:\b|(?=\d))"
    r"|(?-i:(?:\b(?:ALL|TRY|MAD|TOP)\s*\d|\d\s*(?:ALL|TRY|MAD|TOP)\b))|"
    # Codes can touch digits on either side, as in INR2000 and 5000CAD.
    r"₹|€|£|¥|(?:\b|(?<=\d))(?:rupees?|inr|lakhs?|crores?|rs|eur|gbp|cad|aud|nzd|hkd|sgd|mxn|php|"
    r"euros?|pounds?|yen|pesos?|indian|canadian|australian|new zealand|hong kong|singapore)(?:\b|(?=\d))"
    r"|\b(?:ca?|au?|nz|hk|sg|mx)\$",
    re.IGNORECASE,
)
USD = re.compile(r"\$|\b(?:usd|us dollars?|dollars?)\b", re.IGNORECASE)
NUMBER = re.compile(r"(?<![\w.])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?(?![\w]|[,.]\d)")
NUMBER_WORDS = {w: n for n, w in enumerate(SMALL)}
NUMBER_WORDS.update({w: 10 * n for n, w in enumerate(TENS) if n >= 2})
WORD_AMOUNT = re.compile(r"\b(?:" + "|".join(NUMBER_WORDS) + r"|hundred|thousand)\b")
AMOUNT_TOOLS = {
    "simulate_prepayment",
    "compare_payment",
    "request_prepayment",
    "review_charge",
    "request_dispute",
}
STRATEGY_TOOLS = AMOUNT_TOOLS - {"review_charge", "request_dispute"}


def amount(text: str, *, card: bool = False) -> int | None:
    """Return None for omitted amounts and -1 for invalid or ambiguous amounts."""
    text = TRANSACTION_ID.sub(" ", text)
    if card:
        text = CARD_DATE.sub(" ", text)
    text = re.sub(r"\bone[- ]time\b", "", text, flags=re.I)
    text = re.sub(r"\b(?:current|last|previous|this|that) one\b", "", text.lower().strip())
    if re.search(
        r"[-−]\s*\$?\s*\d|\b(?:minus|negative|million|billion|grand|k|half|quarter)\b|\(\s*\$?\d",
        text,
    ):
        return -1
    numbers = NUMBER.findall(text)
    if re.search(r"\d", text):
        if len(numbers) != 1 or len(numbers[0]) > 14 or re.search(r"\d", NUMBER.sub("", text)):
            return -1
        if WORD_AMOUNT.search(text) or re.search(r"\d\s*(?:cents?|%)", text):
            return -1
        return int(Decimal(numbers[0].replace(",", "")) * 100)
    normalized = re.sub(r"\ba\s+(hundred|thousand)\b", r"one \1", text.replace("-", " "))
    tokens = WORD_AMOUNT.findall(normalized)
    if not tokens:
        return None
    if "cents" in normalized or "point" in normalized or len(tokens) > 10:
        return -1
    # Restrict spoken numbers to contiguous whole-dollar phrases, including "twenty five hundred".
    total = group = 0
    seen_thousand = seen_hundred = False
    for token in tokens:
        if token == "thousand":
            if seen_thousand or group <= 0 or group >= 1000:
                return -1
            total, group, seen_thousand, seen_hundred = group * 1000, 0, True, False
        elif token == "hundred":
            if seen_hundred or group <= 0 or group >= 100 or (seen_thousand and group >= 10):
                return -1
            group *= 100
            seen_hundred = True
        else:
            val = NUMBER_WORDS[token]
            if group % 100 >= 20 and val >= 10:
                return -1
            group += val
    n = total + group
    clean = normalized.replace(" and ", " ")
    canonical = words(n).replace("-", " ")
    variants = {canonical}
    if 1100 <= n <= 9999 and n % 100 == 0 and n % 1000 != 0:
        variants.add(f"{words(n // 100).replace('-', ' ')} hundred")
    elif 1101 <= n <= 9999 and n % 1000 >= 100:
        variants.add(f"{words(n // 100).replace('-', ' ')} hundred {words(n % 100).replace('-', ' ')}")
    if not any(variant in clean and tokens == variant.split() for variant in variants):
        return -1
    return n * 100


def strategy(text: str) -> str | None:
    term = re.search(r"\b(term|tenure|shorter|sooner|faster|months? off)\b", text)
    payment = re.search(
        r"(?:reduce|lower|smaller|decrease|cut) (?:my |the )?(?:monthly )?(?:payment|emi|installment)",
        text,
    )
    if term and payment or re.search(r"\b(both|compare)\b", text):
        return "both"
    return "reduce_term" if term else "reduce_payment" if payment else None


def asks_about_increase(text: str) -> bool:
    """Separate an existing bill change from a hypothetical change after prepaying."""
    return bool(
        re.search(
            r"\b(?:emi|payment|installment)\s+(?:(?:has|is|was)\s+)?"
            r"(?:increased|went up|gone up|changed|higher|different)\b"
            r"|\b(?:did|why does) (?:my |the )?(?:monthly )?(?:emi|payment|installment) "
            r"(?:increase|go up|change)\b",
            text,
            re.IGNORECASE,
        )
    )


def denied(session, text: str) -> bool:
    if session.workflow_id == "credit_cards":
        text = TRANSACTION_ID.sub("", text)
    other = (
        r"\b(?:"
        + "|".join(
            re.escape(part)
            + (r"(?=['’]s\b|\s+(?:account|loan|card|payment))" if part in {"Park", "Reed"} else "")
            for profile in PROFILES
            if profile["id"] != session.customer_id
            for part in profile["name"].split()
        )
        + r")\b"
    )
    return bool(
        re.search(
            other + r"|\b(?:cust_|sess_|[lc][nc]-\d)|someone else|another customer", text, re.IGNORECASE
        )
    )


def refuses_action(message: str) -> bool:
    """Reject action refusals without blocking 'I don't recognize this charge'."""
    text = message.lower().replace("’", "'").strip()
    return bool(
        re.search(
            r"\b(?:don't|do not|never|won't|will not)\s+(?:(?:want|need)\s+(?:you\s+)?to\s+)?"
            r"(?:submit|request|file|open|prepare|initiate|start|make|confirm|approve|dispute|"
            r"pay|pre[- ]?pay|escalate|connect|contact|call|talk|speak|ask for|do it|go ahead|"
            r"(?:want|need)\s+(?:an?\s+)?(?:agent|human|representative|dispute|payment|prepayment))\b"
            r"|\b(?:cancel|decline|never\s*mind)\b(?!\s+(?:the\s+)?charge)"
            r"|^no(?:,?\s*thanks?)?[.!?]*$",
            text,
        )
    )


def parse(session, message: str) -> tuple[str, dict]:
    text = message.lower().replace("_", " ").replace("’", "'").strip()
    if denied(session, message):
        return "denied", {}
    if FOREIGN.search(message):
        return "clarify_currency", {}
    negated = refuses_action(text)
    if negated and not re.search(
        r"\b(?:check|show|explain|what|why|when|how|last|latest|failed|early|payoff|options|status)\b",
        text,
    ):
        return "help", {}
    if (
        not negated
        and re.search(
            r"\b(?:escalate|ask for|contact|call|connect|speak|talk|request|need|want)\b"
            r".*\b(?:agent|human|representative|person)\b|^(?:please )?escalate\b",
            text,
        )
        and not re.search(r"\b(?:how|what if|would happen|can i)\b", text)
    ):
        return "escalate_to_agent", {}
    if re.search(r"\bstatus\b|my requests|track my|service requests", text):
        return "request_status", {}
    if re.fullmatch(
        r"(?:yes(?:,? (?:do it|please))?|confirm|review(?: and confirm)?|approve|do it|go ahead)[.!?]*",
        text,
    ):
        return "review_request", {}
    is_card = session.workflow_id == "credit_cards"
    value = amount(text, card=is_card)
    args = {"raw_amount_text": message if value is not None else "", "currency": "USD"}
    if is_card:
        text = card_text(text)
        if (
            not negated
            and re.search(
                r"^(?:please )?(?:dispute|contest|challenge)\b|\b(?:file|submit|request|want to|like to|open)\b.*\bdispute\b",
                text,
            )
            and not re.search(r"\b(?:can i|how|what if|review|eligible|should|whether)\b", text)
        ):
            return "request_dispute", args
        if (
            session.last_scenario is not None
            or TRANSACTION_ID.search(text)
            or CARD_DATE.search(text)
            or any(merchant in text for merchant in MERCHANTS)
            or re.search(r"charge|transaction|purchase|merchant|apex|posted interest|dispute", text)
            or value is not None
        ):
            return "review_charge", args
        return "help", {}
    if re.search(r"failed|failures?|declined|bounce|return fee|waiv|missed", text):
        return "failed_payments", {}
    if re.search(r"emi|payment|installment", text) and (
        re.search(r"differ|went up|increas|higher|gone up|change", text)
        or (value is None and asks_about_increase(text))
    ):
        return ("compare_payment", args) if value is not None else ("explain_payment", {})
    if re.search(
        r"(last|latest|recent|previous) (?:successful |settled |monthly )?(payment|installment|emi)",
        text,
    ):
        return "last_payment", {}
    if "foreclos" in text and not re.search(r"eligib|penalt|fee|pay off|payoff|prepay|close my", text):
        return "clarify_foreclosure", {}
    if value is None and (
        re.search(r"pay[ -]?off|foreclos|options|pay .* in full|close my loan", text)
        or (re.search(r"\bpenalt(?:y|ies)\b", text) and not re.search(r"\blate|overdue|past due", text))
    ):
        return "early_payoff", {}
    choice = strategy(text)
    if choice:
        args["strategy"] = choice
    if (
        (session.last_scenario or {}).get("awaiting_strategy")
        and choice in ("reduce_term", "reduce_payment")
        and re.fullmatch(r"(?:please )?reduce (?:the |my )?(?:term|payment)[.!]?", text)
    ):
        return "request_prepayment", args
    explanation = bool(
        re.search(
            r"increas|went up|higher|gone up|payment change|amount due|(?:why|explain).*(?:installment|emi|payment|fee|due|statement|loan|rate)",
            text,
        )
    )
    if explanation:
        return ("compare_payment", args) if value is not None else ("explain_payment", {})
    if (
        value is None
        and re.search(
            r"\b(?:next|upcoming) (?:scheduled )?(?:monthly )?(?:loan )?(?:emi|payment|installment)\b",
            text,
        )
        and not re.search(r"what if|pre[- ]?pay|extra payment|simulate|compare|reduce", text)
    ):
        return "next_payment", {}
    if (
        not negated
        and re.search(
            r"\b(request|submit|file|prepare|initiate|make|start)\b|i (?:want|would like) to prepay",
            text,
        )
        and (
            re.search(r"pre[- ]?pay|extra|reduce (?:term|payment)|shorten|make (?:a )?payment", text)
            or (
                session.last_scenario
                and re.fullmatch(r"(?:please )?(?:request|submit|prepare) (?:it|that|this)[.!]?", text)
            )
        )
        and not re.search(
            r"\b(?:if|hypothetical|simulate|compare|can i|could i|should|would(?! like)|how|whether|show)\b",
            text,
        )
    ):
        return "request_prepayment", args
    if value is not None or re.search(
        r"what if|pre[- ]?pay|extra payment|instead|simulate|compare|reduce term|reduce payment", text
    ):
        return "simulate_prepayment", args
    return "help", {}
