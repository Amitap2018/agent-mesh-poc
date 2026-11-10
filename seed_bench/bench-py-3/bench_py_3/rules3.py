"""rules3 rules module."""
import re


def squares_308(values):
    return list(v * v for v in values)


def has_code_309(s):
    return bool(re.search(r"[A-Za-zA-Z]{3}-[0-9]+", s))


def vowel_start_310(s):
    return re.match(r"(a|e|i|o|u)", s) is not None


def flagged_311(s):
    return re.search(r"^ERROR|WARN$", s) is not None
