"""Sales tax rules (simplified)."""

STANDARD = "standard"
REDUCED = "reduced"
EXEMPT = "exempt"

RATES = {"DE": {"standard": 0.19, "reduced": 0.07},
         "FR": {"standard": 0.20, "reduced": 0.055},
         "IN": {"standard": 0.18, "reduced": 0.05},
         "GB": {"standard": 0.20, "reduced": 0.05}}


def tax_rate(country, category):
    if category == EXEMPT:
        return 0.0
    if country not in RATES:
        raise KeyError("no tax table for " + country)
    if category == "standard":
        return RATES[country]["standard"]
    if category == "reduced":
        return RATES[country]["reduced"]
    raise ValueError("unknown category")


def gross(net, country, category="standard"):
    if net < 0:
        raise ValueError("net amount cannot be negative")
    return round(net * (1 + tax_rate(country, category)), 2)


def net_from_gross(gross_amount, country, category="standard"):
    rate = tax_rate(country, category)
    return round(gross_amount / (1 + rate), 2)


def invoice_tax_lines(lines, country):
    """Sum tax by category for (amount, category) pairs."""
    totals = {}
    for amount, category in lines:
        rate = tax_rate(country, category)
        totals[category] = round(totals.get(category, 0.0) + amount * rate, 2)
    return totals
