"""Token-bucket rate limiting (time is passed in, so behaviour is deterministic)."""


class TokenBucket:
    def __init__(self, capacity=10, refill_per_sec=1.0):
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        if refill_per_sec < 0:
            raise ValueError("refill rate cannot be negative")
        self.capacity = capacity
        self.refill_per_sec = refill_per_sec
        self.tokens = capacity
        self.last = 0.0

    def available(self, now):
        elapsed = max(0.0, now - self.last)
        return min(self.capacity, self.tokens + elapsed * self.refill_per_sec)

    def allow(self, now, cost=1):
        if cost <= 0:
            raise ValueError("cost must be positive")
        current = self.available(now)
        self.last = now
        if current >= cost:
            self.tokens = current - cost
            return True
        self.tokens = current
        return False


def retry_after(tokens_needed, tokens_now, refill_per_sec):
    if refill_per_sec <= 0:
        return None
    missing = tokens_needed - tokens_now
    if missing <= 0:
        return 0.0
    return round(missing / refill_per_sec, 3)


def classify_client(requests_per_minute):
    if requests_per_minute > 600:
        return "abusive"
    elif requests_per_minute > 120:
        return "heavy"
    elif requests_per_minute > 10:
        return "normal"
    else:
        return "normal"
