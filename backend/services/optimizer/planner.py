"""Match surplus facilities to predicted shortages.

Donors are processed per medicine, most urgent recipient first. Lots move in
FEFO order (soonest expiry first). A candidate that fails a constraint is kept
as a rejected alternative with the reason; it is never turned into a proposal.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date, timedelta

from backend.models.schemas import (
    OptimizerPlanOut,
    ProcurementRecommendationOut,
    TransferRecommendationOut,
)
from backend.services.optimizer.constraints import (
    SAFETY_STOCK_DAYS,
    ReasonCode,
    recipient_capacity_room,
    shipment_arrives_before_expiry,
    shipment_arrives_before_stockout,
    transferable_surplus,
)
from backend.services.optimizer.procurement import (
    order_by,
    purchase_quantity,
    uncovered_safety_gap,
)

CRITICALITY_RANK = {"essential": 0, "high": 1, "normal": 2}
CONFIDENCE_RANK = {"Low": 0, "Medium": 1, "High": 2}


@dataclass(frozen=True)
class FacilityInput:
    facility_id: str
    storage_capacity: int
    storage_used: int


@dataclass(frozen=True)
class PairInput:
    facility_id: str
    facility_code: str
    facility_name: str
    medicine_id: str
    medicine_code: str
    medicine_name: str
    medicine_unit: str
    criticality: str
    current_stock: int
    forecast_daily_demand: float
    days_to_stockout: float | None
    predicted_stockout_date: date | None
    safety_stock_units: int
    confidence: str
    supplier_lead_time_days: int
    unit_price: float


@dataclass(frozen=True)
class BatchInput:
    batch_id: str
    batch_number: str
    facility_id: str
    medicine_id: str
    quantity: int
    expiry_date: date


@dataclass(frozen=True)
class TransitInput:
    from_facility_id: str
    to_facility_id: str
    distance_km: float
    transport_days: float


def _is_recipient(pair: PairInput, safety_days: int) -> bool:
    if pair.forecast_daily_demand <= 1e-6:
        return False
    short_on_days = (
        pair.days_to_stockout is not None and pair.days_to_stockout < float(safety_days)
    )
    short_on_stock = pair.current_stock < pair.safety_stock_units
    return short_on_days or short_on_stock


def _cover_days(pair: PairInput, inbound_qty: int) -> float:
    daily = pair.forecast_daily_demand
    if daily <= 1e-6:
        return math.inf
    if pair.days_to_stockout is not None:
        return float(pair.days_to_stockout) + (inbound_qty / daily)
    return (pair.current_stock + inbound_qty) / daily


def _weaker_confidence(left: str, right: str) -> str:
    if CONFIDENCE_RANK.get(left, 1) <= CONFIDENCE_RANK.get(right, 1):
        return left
    return right


def _arrival_date(anchor: date, transit_days: float) -> date:
    return anchor + timedelta(days=int(math.floor(float(transit_days) + 1e-9)))


def _days_until(anchor: date, expiry: date) -> int:
    return (expiry - anchor).days


def build_plan(
    *,
    dataset: str,
    anchor_date: date,
    pairs: list[PairInput],
    batches: list[BatchInput],
    transits: list[TransitInput],
    facilities: list[FacilityInput] | None = None,
    safety_days: int = SAFETY_STOCK_DAYS,
) -> OptimizerPlanOut:
    """Build ranked transfer proposals, rejected alternatives, and purchase lines."""
    facilities = facilities or []
    expired_qty: dict[tuple[str, str], int] = defaultdict(int)
    for batch in batches:
        if batch.quantity > 0 and _days_until(anchor_date, batch.expiry_date) <= 0:
            expired_qty[(batch.facility_id, batch.medicine_id)] += int(batch.quantity)
    pairs = [_without_expired_stock(pair, expired_qty, anchor_date) for pair in pairs]

    by_med: dict[str, list[PairInput]] = defaultdict(list)
    for pair in pairs:
        by_med[pair.medicine_id].append(pair)

    batches_by: dict[tuple[str, str], list[BatchInput]] = defaultdict(list)
    for batch in batches:
        if batch.quantity > 0:
            batches_by[(batch.facility_id, batch.medicine_id)].append(batch)
    for lots in batches_by.values():
        lots.sort(key=lambda lot: (lot.expiry_date, lot.batch_id))

    transit_map = {
        (row.from_facility_id, row.to_facility_id): row for row in transits
    }
    capacity = {row.facility_id: int(row.storage_capacity) for row in facilities}
    storage_used = {row.facility_id: int(row.storage_used) for row in facilities}
    for pair in pairs:
        capacity.setdefault(pair.facility_id, 10**9)
        storage_used.setdefault(pair.facility_id, 0)

    proposals: list[TransferRecommendationOut] = []
    rejected: list[TransferRecommendationOut] = []
    seen_rejections: set[tuple] = set()
    decision_index = 0

    shipped: dict[tuple[str, str], int] = defaultdict(int)
    received: dict[tuple[str, str], int] = defaultdict(int)
    batch_left: dict[str, int] = {batch.batch_id: batch.quantity for batch in batches}

    def reject(row: TransferRecommendationOut) -> None:
        nonlocal decision_index
        key = (
            row.from_facility_id,
            row.to_facility_id,
            row.medicine_id,
            row.batch_id or "",
            row.reason_code,
        )
        if key in seen_rejections:
            return
        seen_rejections.add(key)
        decision_index += 1
        rejected.append(row.model_copy(update={"decision_index": decision_index}))

    def medicine_key(medicine_id: str) -> tuple:
        group = by_med[medicine_id]
        crit = min(CRITICALITY_RANK.get(pair.criticality, 9) for pair in group)
        recipient_days = [
            pair.days_to_stockout if pair.days_to_stockout is not None else 10**6
            for pair in group
            if _is_recipient(pair, safety_days)
        ]
        earliest = min(recipient_days) if recipient_days else 10**6
        return (crit, earliest, medicine_id)

    for medicine_id in sorted(by_med, key=medicine_key):
        group = by_med[medicine_id]
        pair_by_fac = {pair.facility_id: pair for pair in group}
        recipients = [pair for pair in group if _is_recipient(pair, safety_days)]
        recipients.sort(
            key=lambda pair: (
                pair.days_to_stockout if pair.days_to_stockout is not None else 10**6,
                CRITICALITY_RANK.get(pair.criticality, 9),
                pair.facility_code,
            )
        )
        donors = [
            pair
            for pair in group
            if not _is_recipient(pair, safety_days)
            and transferable_surplus(pair.current_stock, pair.safety_stock_units) > 0
        ]
        donor_ids = {pair.facility_id for pair in donors}

        for recipient in recipients:
            lots_for_donor = {
                donor.facility_id: batches_by.get((donor.facility_id, medicine_id), [])
                for donor in donors
            }

            def donor_sort_key(donor: PairInput) -> tuple:
                lots = lots_for_donor.get(donor.facility_id, [])
                usable = [
                    lot
                    for lot in lots
                    if batch_left.get(lot.batch_id, 0) > 0
                    and _days_until(anchor_date, lot.expiry_date) > 0
                ]
                earliest = usable[0].expiry_date.toordinal() if usable else 10**9
                route = transit_map.get((donor.facility_id, recipient.facility_id))
                transit_days = route.transport_days if route else 10**6
                surplus = transferable_surplus(
                    donor.current_stock, donor.safety_stock_units
                ) - shipped[(donor.facility_id, medicine_id)]
                return (earliest, transit_days, -surplus, donor.facility_code)

            for donor in sorted(donors, key=donor_sort_key):
                gap = _open_gap(recipient, medicine_id, received, safety_days)
                if gap <= 0:
                    break
                surplus_left = transferable_surplus(
                    donor.current_stock, donor.safety_stock_units
                ) - shipped[(donor.facility_id, medicine_id)]
                route = transit_map.get((donor.facility_id, recipient.facility_id))
                if surplus_left <= 0:
                    reject(
                        _blocked(
                            dataset=dataset,
                            donor=donor,
                            recipient=recipient,
                            batch=None,
                            route=route,
                            anchor=anchor_date,
                            quantity=0,
                            reason_code=ReasonCode.DONOR_BELOW_SAFETY,
                            donor_stock_before=donor.current_stock
                            - shipped[(donor.facility_id, medicine_id)],
                            recipient_stock_before=recipient.current_stock
                            + received[(recipient.facility_id, medicine_id)],
                            safety_days=safety_days,
                            inbound=received[(recipient.facility_id, medicine_id)],
                        )
                    )
                    continue
                if route is None:
                    reject(
                        _blocked(
                            dataset=dataset,
                            donor=donor,
                            recipient=recipient,
                            batch=None,
                            route=None,
                            anchor=anchor_date,
                            quantity=min(gap, surplus_left),
                            reason_code=ReasonCode.NO_ROUTE,
                            donor_stock_before=donor.current_stock
                            - shipped[(donor.facility_id, medicine_id)],
                            recipient_stock_before=recipient.current_stock
                            + received[(recipient.facility_id, medicine_id)],
                            safety_days=safety_days,
                            inbound=received[(recipient.facility_id, medicine_id)],
                        )
                    )
                    continue

                cover = _cover_days(
                    recipient, received[(recipient.facility_id, medicine_id)]
                )
                if not shipment_arrives_before_stockout(route.transport_days, cover):
                    reject(
                        _blocked(
                            dataset=dataset,
                            donor=donor,
                            recipient=recipient,
                            batch=_earliest_lot(lots_for_donor.get(donor.facility_id, [])),
                            route=route,
                            anchor=anchor_date,
                            quantity=min(gap, surplus_left),
                            reason_code=ReasonCode.ARRIVES_AFTER_STOCKOUT,
                            donor_stock_before=donor.current_stock
                            - shipped[(donor.facility_id, medicine_id)],
                            recipient_stock_before=recipient.current_stock
                            + received[(recipient.facility_id, medicine_id)],
                            safety_days=safety_days,
                            inbound=received[(recipient.facility_id, medicine_id)],
                        )
                    )
                    continue

                for lot in lots_for_donor.get(donor.facility_id, []):
                    gap = _open_gap(recipient, medicine_id, received, safety_days)
                    surplus_left = transferable_surplus(
                        donor.current_stock, donor.safety_stock_units
                    ) - shipped[(donor.facility_id, medicine_id)]
                    if gap <= 0 or surplus_left <= 0:
                        break
                    remaining = batch_left.get(lot.batch_id, 0)
                    if remaining <= 0:
                        continue
                    days_left = _days_until(anchor_date, lot.expiry_date)
                    donor_before = donor.current_stock - shipped[(donor.facility_id, medicine_id)]
                    recip_before = (
                        recipient.current_stock + received[(recipient.facility_id, medicine_id)]
                    )
                    if days_left <= 0:
                        reject(
                            _blocked(
                                dataset=dataset,
                                donor=donor,
                                recipient=recipient,
                                batch=lot,
                                route=route,
                                anchor=anchor_date,
                                quantity=min(gap, surplus_left, remaining),
                                reason_code=ReasonCode.BATCH_EXPIRED,
                                donor_stock_before=donor_before,
                                recipient_stock_before=recip_before,
                                safety_days=safety_days,
                                inbound=received[(recipient.facility_id, medicine_id)],
                            )
                        )
                        continue
                    if not shipment_arrives_before_expiry(route.transport_days, days_left):
                        reject(
                            _blocked(
                                dataset=dataset,
                                donor=donor,
                                recipient=recipient,
                                batch=lot,
                                route=route,
                                anchor=anchor_date,
                                quantity=min(gap, surplus_left, remaining),
                                reason_code=ReasonCode.ARRIVES_AFTER_EXPIRY,
                                donor_stock_before=donor_before,
                                recipient_stock_before=recip_before,
                                safety_days=safety_days,
                                inbound=received[(recipient.facility_id, medicine_id)],
                            )
                        )
                        continue
                    room = recipient_capacity_room(
                        storage_used[recipient.facility_id],
                        capacity[recipient.facility_id],
                    )
                    if room <= 0:
                        reject(
                            _blocked(
                                dataset=dataset,
                                donor=donor,
                                recipient=recipient,
                                batch=lot,
                                route=route,
                                anchor=anchor_date,
                                quantity=min(gap, surplus_left, remaining),
                                reason_code=ReasonCode.RECIPIENT_CAPACITY,
                                donor_stock_before=donor_before,
                                recipient_stock_before=recip_before,
                                safety_days=safety_days,
                                inbound=received[(recipient.facility_id, medicine_id)],
                            )
                        )
                        break

                    qty = int(min(gap, surplus_left, remaining, room))
                    if qty <= 0:
                        continue

                    decision_index += 1
                    donor_after = donor_before - qty
                    recip_after = recip_before + qty
                    proposals.append(
                        _proposed(
                            dataset=dataset,
                            decision_index=decision_index,
                            donor=donor,
                            recipient=recipient,
                            lot=lot,
                            route=route,
                            anchor=anchor_date,
                            quantity=qty,
                            donor_before=donor_before,
                            donor_after=donor_after,
                            recip_before=recip_before,
                            recip_after=recip_after,
                            days_left=days_left,
                            safety_days=safety_days,
                            inbound_before=received[(recipient.facility_id, medicine_id)],
                        )
                    )
                    shipped[(donor.facility_id, medicine_id)] += qty
                    received[(recipient.facility_id, medicine_id)] += qty
                    batch_left[lot.batch_id] = remaining - qty
                    storage_used[donor.facility_id] = max(
                        0, storage_used[donor.facility_id] - qty
                    )
                    storage_used[recipient.facility_id] += qty

            for other in group:
                if other.facility_id == recipient.facility_id:
                    continue
                if other.facility_id in donor_ids:
                    continue
                route = transit_map.get((other.facility_id, recipient.facility_id))
                expired = expired_qty.get((other.facility_id, medicine_id), 0)
                if other.current_stock <= 0 and expired > 0:
                    code = ReasonCode.BATCH_EXPIRED
                elif other.current_stock <= other.safety_stock_units:
                    code = ReasonCode.DONOR_BELOW_SAFETY
                else:
                    code = ReasonCode.DONOR_INSIDE_WINDOW
                reject(
                    _blocked(
                        dataset=dataset,
                        donor=other,
                        recipient=recipient,
                        batch=_earliest_lot(
                            batches_by.get((other.facility_id, medicine_id), [])
                        ),
                        route=route,
                        anchor=anchor_date,
                        quantity=0,
                        reason_code=code,
                        donor_stock_before=other.current_stock,
                        recipient_stock_before=recipient.current_stock
                        + received[(recipient.facility_id, medicine_id)],
                        safety_days=safety_days,
                        inbound=received[(recipient.facility_id, medicine_id)],
                    )
                )

    ranked = sorted(
        proposals,
        key=lambda row: (-row.score, row.decision_index),
    )
    proposals = [
        row.model_copy(update={"rank": index})
        for index, row in enumerate(ranked, start=1)
    ]
    rejected.sort(key=lambda row: (row.reason_code, row.decision_index))

    procurement = _procurement_lines(
        dataset=dataset,
        anchor_date=anchor_date,
        pairs=pairs,
        shipped=shipped,
        received=received,
    )
    return OptimizerPlanOut(
        dataset=dataset,
        anchor_date=anchor_date,
        safety_stock_days=safety_days,
        proposal_count=len(proposals),
        rejected_count=len(rejected),
        procurement_count=len(procurement),
        proposals=proposals,
        rejected=rejected,
        procurement=procurement,
    )


def _without_expired_stock(
    pair: PairInput,
    expired_qty: dict[tuple[str, str], int],
    anchor: date,
) -> PairInput:
    """Drop already-expired units from on-hand stock so they cannot cover safety stock."""
    expired = expired_qty.get((pair.facility_id, pair.medicine_id), 0)
    if expired <= 0:
        return pair
    usable = max(0, int(pair.current_stock) - expired)
    daily = pair.forecast_daily_demand
    if usable <= 0 or daily <= 1e-6:
        days = 0.0 if usable <= 0 else None
    else:
        days = round(usable / daily, 1)
    stockout = None if days is None else anchor + timedelta(days=int(round(days)))
    return replace(
        pair,
        current_stock=usable,
        days_to_stockout=days,
        predicted_stockout_date=stockout,
    )


def _open_gap(
    recipient: PairInput,
    medicine_id: str,
    received: dict[tuple[str, str], int],
    safety_days: int,
) -> int:
    inbound = received[(recipient.facility_id, medicine_id)]
    gap = recipient.safety_stock_units - (recipient.current_stock + inbound)
    if gap > 0:
        return gap
    cover = _cover_days(recipient, inbound)
    if cover < float(safety_days):
        return max(1, math.ceil((float(safety_days) - cover) * recipient.forecast_daily_demand))
    return 0


def _earliest_lot(lots: list[BatchInput]) -> BatchInput | None:
    usable = [lot for lot in lots if lot.quantity > 0]
    return usable[0] if usable else None


def _proposed(
    *,
    dataset: str,
    decision_index: int,
    donor: PairInput,
    recipient: PairInput,
    lot: BatchInput,
    route: TransitInput,
    anchor: date,
    quantity: int,
    donor_before: int,
    donor_after: int,
    recip_before: int,
    recip_after: int,
    days_left: int,
    safety_days: int,
    inbound_before: int,
) -> TransferRecommendationOut:
    arrival = _arrival_date(anchor, route.transport_days)
    cover = _cover_days(recipient, inbound_before)
    expiry_clause = ""
    if days_left <= 45:
        expiry_clause = (
            f" Batch {lot.batch_number} expires in {days_left} days, so it moves first under FEFO."
        )
    stockout_on = (
        recipient.predicted_stockout_date.isoformat()
        if recipient.predicted_stockout_date
        else "the predicted stockout"
    )
    days_label = (
        f"{recipient.days_to_stockout:.1f}"
        if recipient.days_to_stockout is not None
        else "under 14"
    )
    reason = (
        f"{recipient.facility_name} is forecast to run out of {recipient.medicine_name} "
        f"in {days_label} days "
        f"({recipient.current_stock} {recipient.medicine_unit} on hand, "
        f"safety stock {recipient.safety_stock_units}). "
        f"Move {quantity} {recipient.medicine_unit} from {donor.facility_name}."
        f"{expiry_clause} "
        f"Transit is {route.transport_days:.2f} days ({route.distance_km:.1f} km), "
        f"arriving {arrival.isoformat()}, before stockout on {stockout_on} "
        f"and before expiry on {lot.expiry_date.isoformat()}. "
        f"{donor.facility_name} keeps {donor_after} {donor.medicine_unit}, "
        f"at or above its {donor.safety_stock_units}-unit safety stock "
        f"({safety_days} days)."
    )
    score = _score(
        criticality=recipient.criticality,
        days_to_stockout=recipient.days_to_stockout,
        days_until_expiry=days_left,
        transit_days=route.transport_days,
        quantity=quantity,
    )
    return TransferRecommendationOut(
        dataset=dataset,
        rank=0,
        decision_index=decision_index,
        status="proposed",
        reason_code=ReasonCode.COVER_SHORTAGE,
        from_facility_id=donor.facility_id,
        from_facility_code=donor.facility_code,
        from_facility_name=donor.facility_name,
        to_facility_id=recipient.facility_id,
        to_facility_code=recipient.facility_code,
        to_facility_name=recipient.facility_name,
        medicine_id=recipient.medicine_id,
        medicine_code=recipient.medicine_code,
        medicine_name=recipient.medicine_name,
        medicine_unit=recipient.medicine_unit,
        criticality=recipient.criticality,
        batch_id=lot.batch_id,
        batch_number=lot.batch_number,
        quantity=quantity,
        reason=reason,
        confidence=_weaker_confidence(donor.confidence, recipient.confidence),
        transit_days=route.transport_days,
        distance_km=route.distance_km,
        estimated_arrival_date=arrival,
        recipient_stockout_date=recipient.predicted_stockout_date,
        recipient_days_to_stockout=recipient.days_to_stockout,
        batch_expiry_date=lot.expiry_date,
        days_until_expiry=days_left,
        donor_stock_before=donor_before,
        donor_stock_after=donor_after,
        donor_safety_stock=donor.safety_stock_units,
        recipient_stock_before=recip_before,
        recipient_stock_after=recip_after,
        recipient_safety_stock=recipient.safety_stock_units,
        arrives_before_stockout=shipment_arrives_before_stockout(route.transport_days, cover),
        arrives_before_expiry=True,
        respects_safety_stock=donor_after >= donor.safety_stock_units,
        respects_capacity=True,
        score=score,
    )


def _blocked(
    *,
    dataset: str,
    donor: PairInput,
    recipient: PairInput,
    batch: BatchInput | None,
    route: TransitInput | None,
    anchor: date,
    quantity: int,
    reason_code: str,
    donor_stock_before: int,
    recipient_stock_before: int,
    safety_days: int,
    inbound: int,
) -> TransferRecommendationOut:
    days_left = _days_until(anchor, batch.expiry_date) if batch else None
    transit_days = route.transport_days if route else None
    cover = _cover_days(recipient, inbound)
    arrives_stockout = (
        shipment_arrives_before_stockout(transit_days, cover)
        if transit_days is not None
        else False
    )
    arrives_expiry = (
        shipment_arrives_before_expiry(transit_days, days_left)
        if transit_days is not None and days_left is not None
        else False
    )
    reason = _rejection_text(
        reason_code=reason_code,
        donor=donor,
        recipient=recipient,
        batch=batch,
        route=route,
        quantity=quantity,
        days_left=days_left,
        safety_days=safety_days,
        on_hand=donor_stock_before,
    )
    return TransferRecommendationOut(
        dataset=dataset,
        rank=0,
        decision_index=0,
        status="rejected",
        reason_code=reason_code,
        from_facility_id=donor.facility_id,
        from_facility_code=donor.facility_code,
        from_facility_name=donor.facility_name,
        to_facility_id=recipient.facility_id,
        to_facility_code=recipient.facility_code,
        to_facility_name=recipient.facility_name,
        medicine_id=recipient.medicine_id,
        medicine_code=recipient.medicine_code,
        medicine_name=recipient.medicine_name,
        medicine_unit=recipient.medicine_unit,
        criticality=recipient.criticality,
        batch_id=batch.batch_id if batch else None,
        batch_number=batch.batch_number if batch else None,
        quantity=quantity,
        reason=reason,
        confidence=_weaker_confidence(donor.confidence, recipient.confidence),
        transit_days=transit_days,
        distance_km=route.distance_km if route else None,
        estimated_arrival_date=(
            _arrival_date(anchor, transit_days) if transit_days is not None else None
        ),
        recipient_stockout_date=recipient.predicted_stockout_date,
        recipient_days_to_stockout=recipient.days_to_stockout,
        batch_expiry_date=batch.expiry_date if batch else None,
        days_until_expiry=days_left,
        donor_stock_before=donor_stock_before,
        donor_stock_after=donor_stock_before,
        donor_safety_stock=donor.safety_stock_units,
        recipient_stock_before=recipient_stock_before,
        recipient_stock_after=recipient_stock_before,
        recipient_safety_stock=recipient.safety_stock_units,
        arrives_before_stockout=arrives_stockout,
        arrives_before_expiry=arrives_expiry,
        respects_safety_stock=reason_code
        not in (ReasonCode.DONOR_BELOW_SAFETY, ReasonCode.DONOR_INSIDE_WINDOW),
        respects_capacity=reason_code != ReasonCode.RECIPIENT_CAPACITY,
        score=0.0,
    )


def _rejection_text(
    *,
    reason_code: str,
    donor: PairInput,
    recipient: PairInput,
    batch: BatchInput | None,
    route: TransitInput | None,
    quantity: int,
    days_left: int | None,
    safety_days: int,
    on_hand: int,
) -> str:
    med = recipient.medicine_name
    unit = recipient.medicine_unit
    if reason_code == ReasonCode.DONOR_BELOW_SAFETY:
        return (
            f"{donor.facility_name} cannot send {med} to {recipient.facility_name}. "
            f"On hand is {on_hand} {unit}, and the safety stock is "
            f"{donor.safety_stock_units} {unit} ({safety_days} days of forecast demand)."
        )
    if reason_code == ReasonCode.DONOR_INSIDE_WINDOW:
        days = donor.days_to_stockout if donor.days_to_stockout is not None else 0
        return (
            f"{donor.facility_name} cannot send {med} to {recipient.facility_name}. "
            f"It is itself forecast to stock out in {days:.1f} days, inside the "
            f"{safety_days}-day safety window."
        )
    if reason_code == ReasonCode.NO_ROUTE:
        return (
            f"No transport lane is defined from {donor.facility_name} to "
            f"{recipient.facility_name} for {med}."
        )
    if reason_code == ReasonCode.ARRIVES_AFTER_STOCKOUT:
        transit = route.transport_days if route else 0
        days = recipient.days_to_stockout if recipient.days_to_stockout is not None else 0
        return (
            f"Do not move {quantity} {unit} of {med} from {donor.facility_name} to "
            f"{recipient.facility_name}. Transit is {transit:.2f} days, but "
            f"{recipient.facility_name} stocks out in {days:.1f} days."
        )
    if reason_code == ReasonCode.ARRIVES_AFTER_EXPIRY:
        transit = route.transport_days if route else 0
        label = batch.batch_number if batch else "the batch"
        life = days_left if days_left is not None else 0
        return (
            f"Do not move {quantity} {unit} of {med} batch {label} from {donor.facility_name} "
            f"to {recipient.facility_name}. Transit is {transit:.2f} days and the batch "
            f"expires in {life} days, so it would arrive out of date."
        )
    if reason_code == ReasonCode.BATCH_EXPIRED:
        label = batch.batch_number if batch else "the batch"
        life = abs(days_left or 0)
        return (
            f"Batch {label} at {donor.facility_name} expired {life} days ago and cannot "
            f"be transferred to {recipient.facility_name}."
        )
    room_qty = quantity
    return (
        f"{recipient.facility_name} has no free storage for {room_qty} {unit} of {med} "
        f"from {donor.facility_name}. The shipment would exceed its storage capacity."
    )


def _score(
    *,
    criticality: str,
    days_to_stockout: float | None,
    days_until_expiry: int,
    transit_days: float,
    quantity: int,
) -> float:
    crit = {"essential": 50.0, "high": 30.0, "normal": 10.0}.get(criticality, 10.0)
    urgency = 0.0 if days_to_stockout is None else max(0.0, (SAFETY_STOCK_DAYS - days_to_stockout) * 4.0)
    expiry_bonus = 15.0 if days_until_expiry <= 30 else 0.0
    return round(crit + urgency + expiry_bonus + min(quantity, 40) * 0.1 - transit_days, 2)


def _procurement_lines(
    *,
    dataset: str,
    anchor_date: date,
    pairs: list[PairInput],
    shipped: dict[tuple[str, str], int],
    received: dict[tuple[str, str], int],
) -> list[ProcurementRecommendationOut]:
    lines: list[ProcurementRecommendationOut] = []
    for pair in pairs:
        key = (pair.facility_id, pair.medicine_id)
        inbound = int(received[key])
        outbound = int(shipped[key])
        post = pair.current_stock + inbound - outbound
        qty = purchase_quantity(
            stock_after_transfers=post,
            daily_demand=pair.forecast_daily_demand,
            safety_stock=pair.safety_stock_units,
            lead_time_days=pair.supplier_lead_time_days,
        )
        if qty <= 0:
            continue
        gap = uncovered_safety_gap(post, pair.safety_stock_units)
        when, urgency = order_by(
            anchor=anchor_date,
            stock_after_transfers=post,
            daily_demand=pair.forecast_daily_demand,
            lead_time_days=pair.supplier_lead_time_days,
        )
        reason_code = ReasonCode.SHORTFALL if gap > 0 else ReasonCode.REPLENISHMENT
        when_text = "today" if urgency == "immediate" else when.isoformat()
        if gap > 0:
            reason = (
                f"Redistribution still leaves {pair.facility_name} {gap} {pair.medicine_unit} "
                f"short of the {pair.safety_stock_units}-unit safety stock for {pair.medicine_name} "
                f"({post} on hand after transfers). "
                f"Order {qty} {pair.medicine_unit} by {when_text}. "
                f"Supplier lead time is {pair.supplier_lead_time_days} days, so the order covers "
                f"demand during lead time and restores safety stock on arrival."
            )
        else:
            reason = (
                f"Transfers bring {pair.facility_name} to its safety stock for {pair.medicine_name} "
                f"({post} {pair.medicine_unit} on hand, including {inbound} inbound). "
                f"Order {qty} {pair.medicine_unit} by {when_text} to cover the "
                f"{pair.supplier_lead_time_days}-day supplier lead time "
                f"at {pair.forecast_daily_demand:.2f} {pair.medicine_unit}/day."
            )
        daily = pair.forecast_daily_demand
        cover = round(post / daily, 1) if daily > 1e-6 else None
        lines.append(
            ProcurementRecommendationOut(
                dataset=dataset,
                facility_id=pair.facility_id,
                facility_code=pair.facility_code,
                facility_name=pair.facility_name,
                medicine_id=pair.medicine_id,
                medicine_code=pair.medicine_code,
                medicine_name=pair.medicine_name,
                medicine_unit=pair.medicine_unit,
                criticality=pair.criticality,
                current_stock=pair.current_stock,
                inbound_transfer_qty=inbound,
                outbound_transfer_qty=outbound,
                stock_after_transfers=post,
                forecast_daily_demand=round(daily, 2),
                safety_stock_units=pair.safety_stock_units,
                supplier_lead_time_days=pair.supplier_lead_time_days,
                days_of_cover_after_transfers=cover,
                uncovered_gap_units=gap,
                recommended_order_qty=qty,
                order_by_date=when,
                urgency=urgency,
                estimated_cost=round(qty * pair.unit_price, 2),
                reason_code=reason_code,
                reason=reason,
                confidence=pair.confidence,
            )
        )

    lines.sort(
        key=lambda row: (
            0 if row.urgency == "immediate" else 1,
            row.order_by_date,
            CRITICALITY_RANK.get(row.criticality, 9),
            -row.uncovered_gap_units,
            row.facility_code,
            row.medicine_code,
        )
    )
    return lines
