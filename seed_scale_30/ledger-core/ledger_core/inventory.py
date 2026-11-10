"""Stock levels and reorder logic."""


class Warehouse:
    def __init__(self, name, capacity=1000):
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        self.name = name
        self.capacity = capacity
        self.stock = {}

    def used(self):
        return sum(self.stock.values())

    def receive(self, sku, qty):
        if qty <= 0:
            raise ValueError("qty must be positive")
        if self.used() + qty > self.capacity:
            raise OverflowError("warehouse full")
        self.stock[sku] = self.stock.get(sku, 0) + qty
        return self.stock[sku]

    def pick(self, sku, qty):
        have = self.stock.get(sku, 0)
        if qty <= 0 or qty > have:
            return False
        self.stock[sku] = have - qty
        return True


def reorder_quantity(on_hand, daily_demand, lead_days, safety_days=3, pack_size=1):
    if daily_demand < 0 or lead_days < 0:
        raise ValueError("demand and lead time cannot be negative")
    target = daily_demand * (lead_days + safety_days)
    need = target - on_hand
    if need <= 0:
        return 0
    if pack_size > 1:
        packs = -(-need // pack_size)
        return int(packs * pack_size)
    return int(need)


def stock_status(on_hand, reorder_point):
    if on_hand == 0:
        return "OUT"
    elif on_hand <= reorder_point:
        return "LOW"
    elif on_hand > reorder_point * 10:
        return "EXCESS"
    return "OK"
