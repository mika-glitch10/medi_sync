"""Hard constraints for medicine redistribution.

A shipment is allowed only when every check below passes:
- the donor still holds its safety stock after the shipment
- the batch arrives before the recipient stocks out
- the batch arrives before it expires
- the recipient has room under its storage capacity
"""

from __future__ import annotations

SAFETY_STOCK_DAYS = 14


class ReasonCode:
    COVER_SHORTAGE = "cover_shortage"
    DONOR_BELOW_SAFETY = "donor_below_safety_stock"
    DONOR_INSIDE_WINDOW = "donor_inside_safety_window"
    ARRIVES_AFTER_STOCKOUT = "arrives_after_stockout"
    ARRIVES_AFTER_EXPIRY = "arrives_after_expiry"
    RECIPIENT_CAPACITY = "recipient_capacity"
    BATCH_EXPIRED = "batch_expired"
    NO_ROUTE = "no_route"
    SHORTFALL = "redistribution_shortfall"
    REPLENISHMENT = "replenishment"


def transferable_surplus(stock: int, safety_stock: int) -> int:
    """Units a facility can give away and still keep its safety stock."""
    return max(0, int(stock) - int(safety_stock))


def shipment_arrives_before_stockout(transit_days: float, cover_days: float) -> bool:
    """True when the batch arrives with cover still remaining."""
    return float(transit_days) < float(cover_days)


def shipment_arrives_before_expiry(transit_days: float, days_until_expiry: int) -> bool:
    """True when the batch is still in date on arrival."""
    return int(days_until_expiry) > 0 and float(transit_days) < float(days_until_expiry)


def recipient_capacity_room(storage_used: int, storage_capacity: int) -> int:
    """Free storage units. Already-over-capacity facilities accept nothing further."""
    return max(0, int(storage_capacity) - int(storage_used))
