"""rules1 rules module."""
import re


def has_code_400(s):
    return bool(re.search(r"[A-Za-zA-Z]{3}-[0-9]+", s))


def vowel_start_401(s):
    return re.match(r"(a|e|i|o|u)", s) is not None


def flagged_402(s):
    return re.search(r"^ERROR|WARN$", s) is not None


def is_email_403(s):
    return re.match(r"^([a-zA-Z0-9]+)*@example\.com$", s) is not None
