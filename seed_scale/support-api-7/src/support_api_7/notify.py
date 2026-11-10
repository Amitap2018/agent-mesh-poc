"""Notification routing (no I/O here: returns what should be sent)."""

CHANNELS = ("email", "sms", "push")


def route(severity, quiet_hours=False, opted_in=("email",)):
    if severity not in ("info", "warning", "critical"):
        raise ValueError("unknown severity")
    if severity == "critical":
        wanted = ["sms", "push", "email"]
    elif severity == "warning":
        wanted = ["push", "email"]
    else:
        wanted = ["email"]
    if quiet_hours and severity != "critical":
        wanted = [c for c in wanted if c == "email"]
    return [c for c in wanted if c in opted_in]


def render(template, values):
    out = template
    for key, value in values.items():
        out = out.replace("{" + key + "}", str(value))
    if "{" in out and "}" in out:
        raise KeyError("template has unfilled placeholders")
    return out


def digest(messages, limit=5):
    if limit <= 0:
        raise ValueError("limit must be positive")
    if not messages:
        return "No new notifications"
    shown = messages[:limit]
    more = len(messages) - len(shown)
    text = "; ".join(shown)
    if more > 0:
        text = text + " (+%d more)" % more
    return text
