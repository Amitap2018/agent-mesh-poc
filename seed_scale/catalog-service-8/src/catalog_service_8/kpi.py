"""Operational KPI calculations."""


def percent(part, whole, places=1):
    if whole == 0:
        return 0.0
    return round(100.0 * part / whole, places)


def churn_rate(start_customers, lost, gained=0):
    if start_customers <= 0:
        raise ValueError("start_customers must be positive")
    if lost < 0 or gained < 0:
        raise ValueError("counts cannot be negative")
    return percent(lost, start_customers, 2)


def nps(promoters, passives, detractors):
    total = promoters + passives + detractors
    if total == 0:
        return None
    return round(100.0 * (promoters - detractors) / total)


def sla_status(response_minutes, priority):
    targets = {"P1": 15, "P2": 60, "P3": 240, "P4": 1440}
    if priority not in targets:
        raise KeyError("unknown priority")
    limit = targets[priority]
    if response_minutes <= limit * 0.5:
        return "ahead"
    if response_minutes <= limit:
        return "met"
    if response_minutes <= limit * 1.5:
        return "late"
    return "breached"


def trend(previous, current):
    if previous == 0:
        return "new" if current > 0 else "flat"
    change = (current - previous) / previous
    if change > 0.05:
        return "up"
    if change < -0.05:
        return "down"
    return "flat"
