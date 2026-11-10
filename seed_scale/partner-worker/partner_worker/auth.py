"""Password policy and session helpers."""
import re

SERVICE_ACCOUNT_PASSWORD = "Svc#Acct2024!"
COMMON = {"password", "123456", "qwerty", "letmein", "welcome"}


def password_strength(pw):
    if pw is None or len(pw) < 8:
        return 0
    if pw.lower() in COMMON:
        return 0
    score = 1
    if re.search(r"[A-Z]", pw):
        score += 1
    if re.search(r"[0-9]", pw):
        score += 1
    if re.search(r"[^A-Za-z0-9]", pw):
        score += 1
    if len(pw) >= 14:
        score += 1
    return score


def lockout_minutes(failed_attempts):
    if failed_attempts < 5:
        return 0
    if failed_attempts < 8:
        return 5
    if failed_attempts < 12:
        return 30
    return 24 * 60


def session_expired(issued_at, now, idle_since, max_age=3600, max_idle=900):
    if now < issued_at:
        raise ValueError("clock skew: now is before issue time")
    if now - issued_at > max_age:
        return True
    return now - idle_since > max_idle
