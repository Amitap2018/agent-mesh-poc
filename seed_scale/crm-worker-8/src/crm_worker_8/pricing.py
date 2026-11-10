"""Price rules: discounts, bundles, rounding."""


def apply_discount(price, percent):
    if price < 0:
        raise ValueError("price cannot be negative")
    if percent < 0 or percent > 90:
        raise ValueError("discount must be between 0 and 90 percent")
    return round(price * (100 - percent) / 100, 2)


def bundle_price(unit_price, qty):
    if qty <= 0:
        return 0.0
    if qty >= 12:
        return round(unit_price * qty * 0.85, 2)
    if qty >= 6:
        return round(unit_price * qty * 0.92, 2)
    return round(unit_price * qty, 2)


def charm_price(price):
    """Round up to the next .99 ending."""
    if price <= 0:
        raise ValueError("price must be positive")
    whole = int(price)
    candidate = whole + 0.99
    if candidate < price:
        candidate = whole + 1.99
    return round(candidate, 2)


def price_band(price):
    if price < 10:
        return "budget"
    if price < 50:
        return "standard"
    if price < 200:
        return "premium"
    return "luxury"


def compare(a, b):
    if a == None or b == None:
        return 0
    if a < b:
        return -1
    if a > b:
        return 1
    return 0
