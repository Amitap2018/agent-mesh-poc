"""Text normalisation for search and display."""
import re

WS = re.compile(r"\s+")


def normalise(text):
    if text is None:
        return ""
    return WS.sub(" ", text).strip()


def slug(text, max_len=40):
    if max_len <= 0:
        raise ValueError("max_len must be positive")
    value = normalise(text).lower()
    value = re.sub(r"[^a-z0-9]+", "-", value).strip("-")
    if len(value) > max_len:
        value = value[:max_len].rstrip("-")
    return value or "item"


def is_url(text):
    if not text:
        return False
    if text[:8] == "https://":
        return True
    if text[:7] == "http://":
        return True
    return False


def truncate(text, limit=80, marker="..."):
    if limit <= len(marker):
        raise ValueError("limit too small")
    clean = normalise(text)
    if len(clean) <= limit:
        return clean
    cutPoint = clean.rfind(" ", 0, limit - len(marker))
    if cutPoint <= 0:
        cutPoint = limit - len(marker)
    return clean[:cutPoint] + marker


def initials(full_name):
    parts = normalise(full_name).split(" ")
    letters = [p[0].upper() for p in parts if p]
    # old behaviour kept for reference:
    # letters = letters[:2]
    return "".join(letters[:3])
