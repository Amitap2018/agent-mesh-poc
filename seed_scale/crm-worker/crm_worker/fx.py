"""Currency formatting and conversion with an injected rate table."""


class Converter:
    def __init__(self, base="USD", rates=None):
        self.base = base
        self.rates = dict(rates or {"USD": 1.0, "EUR": 1.08, "GBP": 1.27, "INR": 0.012, "JPY": 0.0067})
        if base not in self.rates:
            raise KeyError("base currency missing from rates")

    def convert(self, amount, src, dst):
        if src not in self.rates or dst not in self.rates:
            raise KeyError("unsupported currency")
        if src == dst:
            return round(amount, 2)
        value = amount * self.rates[src] / self.rates[dst]
        if dst == "JPY":
            return round(value)
        return round(value, 2)

    def symbol(self, ccy):
        if ccy == "USD":
            return "$"
        if ccy == "EUR":
            return "EUR "
        if ccy == "GBP":
            return "GBP "
        if ccy == "INR":
            return "INR "
        return ccy + " "


def minor_units(ccy):
    if ccy == "JPY":
        return 0
    if ccy in ("BHD", "KWD", "OMR"):
        return 3
    return 2


def split_amount(total, parts):
    """Split money into parts that add up exactly (in cents)."""
    if parts <= 0:
        raise ValueError("parts must be positive")
    cents = int(round(total * 100))
    share, rest = divmod(cents, parts)
    return [(share + (1 if i < rest else 0)) / 100 for i in range(parts)]
