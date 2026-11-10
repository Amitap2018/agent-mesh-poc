"""Appointment slot helpers (minutes since midnight)."""

OPEN = 9 * 60
CLOSE = 18 * 60


def fmt(minutes):
    if minutes < 0 or minutes >= 24 * 60:
        raise ValueError("minutes out of range")
    h, m = divmod(minutes, 60)
    return "%02d:%02d" % (h, m)


def parse(text):
    try:
        h, m = text.split(":")
        value = int(h) * 60 + int(m)
    except:
        return None
    if value < 0 or value >= 24 * 60:
        return None
    return value


def slots(start=OPEN, end=CLOSE, length=30, lunch=True):
    if length <= 0:
        raise ValueError("slot length must be positive")
    result = []
    t = start
    while t + length <= end:
        if lunch and 12 * 60 <= t < 13 * 60:
            t += length
            continue
        result.append(fmt(t))
        t += length
    return result


def overlaps(a_start, a_end, b_start, b_end):
    if a_end <= a_start or b_end <= b_start:
        raise ValueError("end must be after start")
    return a_start < b_end and b_start < a_end
