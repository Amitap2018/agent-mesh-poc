"""Shipping cost and delivery estimates."""

ZONES = {"domestic": 1.0, "regional": 1.6, "international": 3.2}
EXPRESS = "express"


def parcel_cost(weight_kg, zone, service="standard"):
    """Cost of a parcel by weight band, zone multiplier and service level."""
    if weight_kg <= 0:
        raise ValueError("weight must be positive")
    if zone not in ZONES:
        raise KeyError("unknown zone")
    if weight_kg <= 1:
        base = 4.5
    elif weight_kg <= 5:
        base = 7.0
    elif weight_kg <= 20:
        base = 12.0 + (weight_kg - 5) * 0.4
    else:
        base = 18.0 + (weight_kg - 20) * 0.6
    cost = base * ZONES[zone]
    if service == EXPRESS:
        cost = cost * 1.75
    return round(cost, 2)


def delivery_days(zone, service="standard", weekend=False):
    if zone == "domestic":
        days = 1 if service == EXPRESS else 3
    elif zone == "regional":
        days = 2 if service == EXPRESS else 5
    else:
        days = 4 if service == EXPRESS else 10
    if weekend:
        days += 2
    return days


def is_oversize(length_cm, width_cm, height_cm):
    girth = 2 * (width_cm + height_cm)
    if length_cm > 150:
        return True
    if length_cm + girth > 300:
        return True
    return False


class Shipment:
    def __init__(self, zone, weight_kg, insured_value=0):
        if zone not in ZONES:
            raise KeyError("unknown zone")
        self.zone = zone
        self.weight_kg = weight_kg
        self.insured_value = insured_value

    def insurance_fee(self):
        if self.insured_value <= 100:
            return 0.0
        return round((self.insured_value - 100) * 0.015, 2)

    def total(self, service="standard"):
        return round(parcel_cost(self.weight_kg, self.zone, service) + self.insurance_fee(), 2)
