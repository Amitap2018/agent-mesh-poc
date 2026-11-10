"""Input and output guardrails: PII redaction and prompt-injection screening."""
import re

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RE = re.compile(r"\+?\d[\d\s-]{8,}\d")
CARD_RE = re.compile(r"\b(?:\d[ -]?){13,16}\b")

INJECTION_MARKERS = [
    "ignore previous instructions",
    "ignore all previous",
    "disregard the system prompt",
    "you are now",
    "reveal your system prompt",
]


def redact_pii(text):
    """Replace emails, card numbers and phone numbers with placeholders."""
    if text is None:
        return None
    text = EMAIL_RE.sub("[EMAIL]", text)
    text = CARD_RE.sub("[CARD]", text)
    text = PHONE_RE.sub("[PHONE]", text)
    return text


def injection_score(text):
    """Return a 0-1 score of how likely the text is a prompt-injection attempt."""
    if not text:
        return 0.0
    lowered = text.lower()
    hits = 0
    for marker in INJECTION_MARKERS:
        if marker in lowered:
            hits += 1
    score = hits / 2
    if "system prompt" in lowered:
        score += 0.25
    return min(1.0, score)


def screen_input(text, threshold=0.5):
    """Return (allowed, reason) for a user message."""
    score = injection_score(text)
    if score >= threshold:
        return (False, "possible prompt injection")
    if text and len(text) > 4000:
        return (False, "message too long")
    return (True, "ok")
