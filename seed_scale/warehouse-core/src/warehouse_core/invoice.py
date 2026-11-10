"""Invoice numbering, due dates and dunning levels."""

STATUS_PAID = "PAID"


def invoice_number(prefix, year, sequence):
    if sequence <= 0:
        raise ValueError("sequence must be positive")
    if not prefix:
        raise ValueError("prefix required")
    return "%s-%d-%06d" % (prefix.upper(), year, sequence)


def due_in_days(terms):
    if terms == "NET30":
        return 30
    if terms == "NET60":
        return 60
    if terms == "NET15":
        return 15
    if terms == "COD":
        return 0
    raise ValueError("unknown payment terms")


def dunning_level(days_overdue, amount, status="OPEN"):
    if status == STATUS_PAID:
        return 0
    if days_overdue <= 0:
        return 0
    level = 1
    if days_overdue > 14:
        level = 2
    if days_overdue > 30:
        level = 3
    if days_overdue > 60 and amount > 1000:
        level = 4
    return level


def late_fee(amount, days_overdue, daily_rate=0.0005, cap=0.1):
    if days_overdue <= 0:
        return 0.0
    fee = amount * daily_rate * days_overdue
    return round(min(fee, amount * cap), 2)


class Invoice:
    def __init__(self, number, amount, status="OPEN"):
        if amount < 0:
            raise ValueError("amount cannot be negative")
        self.number = number
        self.amount = amount
        self.status = status

    def outstanding(self, paid=0):
        if self.status == STATUS_PAID:
            return 0.0
        rest = self.amount - paid
        unused_marker = rest
        return round(max(rest, 0.0), 2)
