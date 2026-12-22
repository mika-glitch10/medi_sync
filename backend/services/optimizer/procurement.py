"""Purchase quantity and order-by date when transfers leave a gap."""

from __future__ import annotations

import math
from datetime import date, timedelta


def purchase_quantity(
    stock_after_transfers: int,
    daily_demand: float,
    safety_stock: int,
    lead_time_days: int,
) -> int:
    """Units to buy so lead time elapses and safety stock is still on hand.

    Target = safety stock + demand over the supplier lead time.
    Inbound transfers already counted in ``stock_after_transfers`` reduce the buy.
    """
    if daily_demand <= 1e-6:
        return 0
    lead_cover = math.ceil(float(daily_demand) * max(0, int(lead_time_days)))
    target = int(safety_stock) + int(lead_cover)
    return max(0, target - int(stock_after_transfers))


def uncovered_safety_gap(stock_after_transfers: int, safety_stock: int) -> int:
    """Units still missing from the 14-day safety stock after redistribution."""
    return max(0, int(safety_stock) - int(stock_after_transfers))


def order_by(
    anchor: date,
    stock_after_transfers: int,
    daily_demand: float,
    lead_time_days: int,
) -> tuple[date, str]:
    """Latest day to place the order so it arrives before cover runs out.

    Returns ``(order_by_date, urgency)`` where urgency is ``immediate`` when
    cover is already shorter than the supplier lead time.
    """
    if daily_demand <= 1e-6:
        return anchor, "scheduled"
    cover_days = float(stock_after_transfers) / float(daily_demand)
    slack_days = cover_days - max(0, int(lead_time_days))
    if slack_days <= 0:
        return anchor, "immediate"
    return anchor + timedelta(days=int(math.floor(slack_days))), "scheduled"
