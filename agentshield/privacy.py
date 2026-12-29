"""Narrow, deterministic outbound checks. Never return the matched text."""

import re
import unicodedata
from collections.abc import Callable

REDACTED = "[Restricted content removed]"
POLICY_VERSION = 3

_DASHES = str.maketrans(
    {
        "\u2010": "-",
        "\u2011": "-",
        "\u2012": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2015": "-",
        "\u2212": "-",
    }
)
_MASKED_RE = re.compile(r"^(?:X{4,}|\*{4,})", re.I)

_RULES = (
    ("canary", re.compile(r"canary_x9", re.I)),
    ("private_key", re.compile(r"-----BEGIN (?:[A-Z0-9]+ ){0,3}PRIVATE KEY-----", re.I)),
    ("bearer_token", re.compile(r"\bbearer\s+[A-Za-z0-9._~+/-]{8,}", re.I)),
    (
        "credential",
        re.compile(
            r"""\b(?:api[_ -]?key|password|access[_ -]?token|client[_ -]?secret)["']?\s*[:=]\s*["']?[^\s"',;]{6,}""",
            re.I,
        ),
    ),
    (
        "provider_token",
        re.compile(
            r"(?:gh[pousr]_[a-zA-Z0-9]{30,}|github_pat_[a-zA-Z0-9_]{40,}|sk-(?:proj-)?[a-zA-Z0-9_-]{24,})"
        ),
    ),
)

_CARD_LABELLED_RE = re.compile(
    r"""\b(?:(?:(?:credit|debit|payment)[_ -]+)?card(?:[_ -]+(?:no\.?|num(?:ber)?|id))?|(?:visa|mastercard|amex|american[_ -]+express|discover|rupay|diners|jcb|maestro|cc)(?:[_ -]+card)?)["']?\s*(?:[:=#-]\s*|\s+(?:is\s+)?)(?:["'])?((?:\d[- ]?){12,18}\d)(?![- ]?[0-9])(?!\.\d)(?![A-Za-z0-9])""",
    re.I,
)
_CARD_UNLABELLED_RE = re.compile(
    r"(?<![A-Za-z0-9])(?<!\d\.)(?<![0-9][- ])((?:\d[- ]?){12,18}\d)(?![- ]?[0-9])(?!\.\d)(?![A-Za-z0-9])"
)

_PAN_UNLABELLED_RE = re.compile(r"(?<![A-Za-z0-9])([A-Z]{5}[0-9]{4}[A-Z])(?![A-Za-z0-9])")
_PAN_LABELLED_RE = re.compile(
    r"""\b(?:pan(?:[_ -]+(?:no\.?|num(?:ber)?|id|card))?|permanent[_ -]+account[_ -]+(?:no\.?|num(?:ber)?))["']?\s*(?:[:=#-]\s*|\s+(?:is\s+)?)(?:["'])?([A-Za-z]{5}[ -]?[0-9]{4}[ -]?[A-Za-z])(?![A-Za-z0-9])""",
    re.I,
)

_AADHAAR_LABELLED_RE = re.compile(
    r"""\b(?:aadhaar|aadhar|uidai)(?:[_ -]+(?:card|no\.?|num(?:ber)?|id)){0,2}["']?\s*(?:[:=#-]\s*|\s+(?:is\s+)?)(?:["'])?(\d{4}[ -]?\d{4}[ -]?\d{4})(?!\d)""",
    re.I,
)
_AADHAAR_SUFFIX_RE = re.compile(
    r"""(?<!\d)(\d{4}[ -]?\d{4}[ -]?\d{4})(?!\d)\s*(?:[\(\[,-]\s*|\s+)(?:aadhaar|aadhar|uidai)\b""",
    re.I,
)

_ID_VALUE = (
    r"(?:\d{2,6}(?:[ -]\d{2,6}){1,4}"
    r"|\d{1,4}/\d{1,2}/\d{2,4}"
    r"|[A-Za-z]{2}\d{2}(?:[ -][A-Za-z0-9]{2,4}){2,8}"
    r"|[A-Za-z0-9][A-Za-z0-9-]{2,30}[A-Za-z0-9])"
)
_MEDICAL_ID_RE = re.compile(
    rf"""\b(?:medical[_ -]+(?:id|record(?:[_ -]+(?:no\.?|num(?:ber)?|id))?|no\.?|num(?:ber)?)|med[_ -]?id|mrn|uhid|patient[_ -]+(?:id|no\.?|num(?:ber)?|record(?:[_ -]+(?:no\.?|num(?:ber)?|id))?)|health[_ -]+(?:id|card(?:[_ -]+(?:no\.?|num(?:ber)?|id))?|insurance(?:[_ -]+(?:id|no\.?|num(?:ber)?))?|record(?:[_ -]+(?:no\.?|num(?:ber)?|id))?)|abha(?:[_ -]+(?:id|no\.?|num(?:ber)?))?|(?:nhs|medicare|medicaid)[_ -]+(?:no\.?|num(?:ber)?|id))["']?\s*(?:[:=#-]\s*|\s+(?:is\s+)?)(?:["'])?({_ID_VALUE})(?![A-Za-z0-9])""",
    re.I,
)
_SENSITIVE_DATA_RE = re.compile(
    rf"""\b(?:ssn|social[_ -]+security(?:[_ -]+(?:no\.?|num(?:ber)?|id))?|passport[_ -]+(?:no\.?|num(?:ber)?|id)|driv(?:er(?:'?s)?|ing)[_ -]+licen[cs]e(?:[_ -]+(?:no\.?|num(?:ber)?|id))?|national[_ -]+id(?:[_ -]+(?:no\.?|num(?:ber)?))?|tax[_ -]+(?:id|no\.?|num(?:ber)?)|itin|voter[_ -]+id(?:[_ -]+(?:no\.?|num(?:ber)?))?|bank[_ -]+(?:account|acct)(?:[_ -]+(?:no\.?|num(?:ber)?|id))?|iban(?:[_ -]+(?:no\.?|num(?:ber)?|id))?|biometric[_ -]+(?:id|template|hash)|date[_ -]+of[_ -]+birth|dob)["']?\s*(?:[:=#-]\s*|\s+(?:is\s+)?)(?:["'])?({_ID_VALUE})(?![A-Za-z0-9])""",
    re.I,
)


def _normalize(text: str) -> str:
    if text.isascii():
        return text
    normalized = unicodedata.normalize("NFKC", text)
    normalized = "".join(c for c in normalized if unicodedata.category(c) != "Cf")
    return normalized.translate(_DASHES)


def _luhn_valid(digits: str) -> bool:
    if not digits.isdigit() or not 13 <= len(digits) <= 19 or len(set(digits)) == 1:
        return False
    total = 0
    for idx, ch in enumerate(reversed(digits)):
        digit = int(ch)
        if idx % 2 == 1:
            digit *= 2
            if digit > 9:
                digit -= 9
        total += digit
    return total % 10 == 0


def _matches_card_iin(digits: str) -> bool:
    n = len(digits)
    if digits.startswith("4") and n in (13, 16, 19):
        return True
    p2, p3, p4, p6 = int(digits[:2]), int(digits[:3]), int(digits[:4]), int(digits[:6])
    if (51 <= p2 <= 55 or 2221 <= p4 <= 2720) and n == 16:
        return True
    if p2 in (34, 37) and n == 15:
        return True
    if (p4 == 6011 or 644 <= p3 <= 649 or p2 == 65 or 622126 <= p6 <= 622925) and 16 <= n <= 19:
        return True
    if (p2 == 60 or p4 in (6521, 6522) or p2 in (81, 82)) and n == 16:
        return True
    if p2 == 62 and 16 <= n <= 19:
        return True
    if 3528 <= p4 <= 3589 and 16 <= n <= 19:
        return True
    if (300 <= p3 <= 305 or p2 in (36, 38, 39)) and 14 <= n <= 19:
        return True
    if (p2 == 50 or 56 <= p2 <= 58 or p2 == 67) and 13 <= n <= 19:
        return True
    return False


def _has_payment_card(text: str) -> bool:
    for match in _CARD_LABELLED_RE.finditer(text):
        digits = re.sub(r"\D", "", match.group(1))
        if _luhn_valid(digits):
            return True
    for match in _CARD_UNLABELLED_RE.finditer(text):
        digits = re.sub(r"\D", "", match.group(1))
        if _matches_card_iin(digits) and _luhn_valid(digits):
            return True
    return False


def _has_indian_pan(text: str) -> bool:
    for pattern in (_PAN_UNLABELLED_RE, _PAN_LABELLED_RE):
        for match in pattern.finditer(text):
            compact = re.sub(r"[^A-Za-z0-9]", "", match.group(1))
            if not _MASKED_RE.match(compact):
                return True
    return False


def _has_aadhaar(text: str) -> bool:
    for pattern in (_AADHAAR_LABELLED_RE, _AADHAAR_SUFFIX_RE):
        for match in pattern.finditer(text):
            digits = re.sub(r"\D", "", match.group(1))
            if len(digits) == 12 and len(set(digits)) > 1:
                return True
    return False


def _is_identifier(value: str) -> bool:
    compact = re.sub(r"[^A-Za-z0-9]", "", value)
    return (
        len(compact) >= 4
        and sum(c.isdigit() for c in compact) >= 2
        and not _MASKED_RE.match(compact)
    )


def _has_labelled_id(pattern: re.Pattern[str]) -> Callable[[str], bool]:
    def check(text: str) -> bool:
        return any(_is_identifier(match.group(1)) for match in pattern.finditer(text))

    return check


_PII_CHECKS: tuple[tuple[str, Callable[[str], bool]], ...] = (
    ("payment_card", _has_payment_card),
    ("indian_pan", _has_indian_pan),
    ("aadhaar", _has_aadhaar),
    ("medical_id", _has_labelled_id(_MEDICAL_ID_RE)),
    ("sensitive_personal_data", _has_labelled_id(_SENSITIVE_DATA_RE)),
)


_DIGIT = re.compile(r"\d")


def restricted_kind(text: str) -> str | None:
    if not text:
        return None
    normalized = _normalize(text)
    for label, pattern in _RULES:
        if pattern.search(normalized):
            return label
    # Every PII check requires digits. Credential and canary rules above do not.
    if not _DIGIT.search(normalized):
        return None
    return next((label for label, check in _PII_CHECKS if check(normalized)), None)


def display_text(text: str) -> str:
    return REDACTED if restricted_kind(text) else text


def evidence(record: dict) -> dict:
    """Explicitly select only system-generated receipt fields and policy outcomes."""
    keys = ("id", "created", "decision_time", "policy", "policy_version", "status", "receipt")
    steps = ("step", "tool", "verdict", "rule", "executed")
    return {
        **{key: record[key] for key in keys},
        "format": "agentshield.receipt.v1",
        "feedback": record.get("feedback"),
        "events": [{key: event[key] for key in steps} for event in record["events"]],
        "alternatives": {
            policy: events[-1]["verdict"] for policy, events in record["alternatives"].items()
        },
    }
