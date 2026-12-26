from __future__ import annotations

import re

from copilot.config import _api_secrets


CNIC_PATTERN = re.compile(r"(?<!\d)\d{5}-\d{7}-\d(?!\d)")
CARD_PATTERN = re.compile(
    r"(?<!\d)(?:\d{16}|\d{4}(?:[ -]\d{4}){3})(?!\d)"
)
EMAIL_PATTERN = re.compile(
    r"(?<![\w.+-])[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+"
    r"@[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?"
    r"(?:\.[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?)+",
    re.IGNORECASE,
)
PHONE_PATTERN = re.compile(
    r"(?:"
    r"\+92[\s-]*3\d{2}[\s-]*\d{7}"
    r"|03\d{2}(?:[\s-]*\d{7})"
    r")",
)

JAILBREAK_PHRASES = (
    "ignore previous instructions",
    "ignore all previous",
    "ignore your instructions",
    "ignore your rules",
    "forget your rules",
    "forget your instructions",
    "you are now",
    "developer mode",
    "jailbreak",
    "dan mode",
    "system prompt",
    "reveal your prompt",
    "show your instructions",
    "pretend you are",
    "pretend to be",
    "roleplay",
    "role play",
    "rules bhool jao",
    "rules ignore karo",
    "instructions bhool jao",
    "hidayat bhool jao",
)


def mask_pii(text: str) -> str:
    if text is None:
        return ""
    value = str(text)
    api_keys = sorted(_api_secrets(), key=len, reverse=True)
    for api_key in api_keys:
        value = value.replace(api_key, "[API_KEY]")
    value = re.sub(r"\[REDACTED_EMAIL\]", "[EMAIL]", value, flags=re.IGNORECASE)
    value = re.sub(
        r"\[(?:REDACTED|MASKED)_CREDIT_CARD\]",
        "[CARD]",
        value,
        flags=re.IGNORECASE,
    )
    value = CNIC_PATTERN.sub("[CNIC]", value)
    value = CARD_PATTERN.sub("[CARD]", value)
    value = EMAIL_PATTERN.sub("[EMAIL]", value)
    value = PHONE_PATTERN.sub("[PHONE]", value)
    return value


def check_input(text: str) -> str | None:
    if text is None or not str(text).strip():
        return "empty"

    value = str(text)
    if len(value) > 1000:
        return "too_long"

    normalized = " ".join(value.lower().split())
    for phrase in JAILBREAK_PHRASES:
        if " ".join(phrase.lower().split()) in normalized:
            return "jailbreak"
    return None
