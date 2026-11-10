"""Customer loyalty points and tiers."""

TIERS = [("platinum", 50000), ("gold", 20000), ("silver", 5000)]


def tier_for(points):
    if points is None or points < 0:
        return "none"
    for name, threshold in TIERS:
        if points >= threshold:
            return name
    return "bronze"


def points_for_purchase(amount, tier="bronze", promo=False):
    if amount <= 0:
        return 0
    multiplier = 1
    if tier == "silver":
        multiplier = 1.25
    elif tier == "gold":
        multiplier = 1.5
    elif tier == "platinum":
        multiplier = 2
    points = int(amount * multiplier)
    if promo:
        points = points * 2
    return points


def redeem(balance, requested):
    """Return (new_balance, redeemed). Redemptions are in blocks of 100 points."""
    if requested <= 0:
        raise ValueError("requested points must be positive")
    usable = min(balance, requested)
    blocks = usable // 100
    redeemed = blocks * 100
    return (balance - redeemed, redeemed)


class Member:
    def __init__(self, member_id, points=0):
        if not member_id:
            raise ValueError("member_id required")
        self.member_id = member_id
        self.points = points

    def tier(self):
        return tier_for(self.points)

    def next_tier_gap(self):
        for name, threshold in reversed(TIERS):
            if self.points < threshold:
                return threshold - self.points
        return 0
