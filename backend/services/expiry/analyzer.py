"""Medicine batch expiry projection (FEFO) & pair risk scoring service."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.models.entities import Batch, ConsumptionLog, Facility, Medicine
from backend.models.schemas import (
    BatchExpiryOut,
    ExpirySummaryOut,
    PairRiskScoreOut,
    StockoutForecastOut,
)
from backend.services.forecast import forecast_all_pairs


def _resolve_anchor_date(
    db: Session, dataset: str, reference_date: date | None
) -> date:
    if reference_date is not None:
        return reference_date
    max_log_date = (
        db.query(func.max(ConsumptionLog.date))
        .filter(ConsumptionLog.dataset == dataset)
        .scalar()
    )
    return (max_log_date + timedelta(days=1)) if max_log_date else date.today()


def _classify_expiry_risk_and_action(
    days_until_expiry: int,
    quantity: int,
    estimated_wasted: int,
    medicine_unit: str,
) -> tuple[str, str, str]:
    if days_until_expiry <= 0:
        return (
            "expired",
            "quarantine",
            f"Batch expired {abs(days_until_expiry)}d ago; quarantine and remove {quantity} {medicine_unit}.",
        )

    waste_ratio = estimated_wasted / max(quantity, 1)
    if estimated_wasted > 0:
        risk = "critical" if (days_until_expiry <= 30 or waste_ratio >= 0.3) else "at_risk"
        if days_until_expiry <= 14:
            return (
                risk,
                "discount_redistribute",
                f"~{estimated_wasted} {medicine_unit} projected unused before expiry in {days_until_expiry}d; discount-redistribute or partner-clinic allocate immediately.",
            )
        return (
            risk,
            "transfer",
            f"~{estimated_wasted} {medicine_unit} projected to expire unused in {days_until_expiry}d; transfer surplus FEFO stock to a high-demand facility.",
        )

    if days_until_expiry <= 45:
        return (
            "at_risk",
            "prioritise_fefo",
            f"Expires in {days_until_expiry}d; dispense first under strict FEFO to avoid wastage.",
        )

    return (
        "safe",
        "monitor",
        f"Projected to be consumed before expiry ({days_until_expiry}d remaining).",
    )


def compute_pair_risk_score(
    days_to_stockout: float | None,
    criticality: str,
    estimated_units_wasted: int,
    current_stock: int,
) -> tuple[float, str]:
    """Combine stockout urgency, criticality, and expiry waste risk into a 0-100 score."""
    # 1. Stockout urgency (0..65)
    if days_to_stockout is None:
        stockout_pts = 0.0
    elif days_to_stockout <= 0:
        stockout_pts = 65.0
    elif days_to_stockout <= 3.0:
        stockout_pts = 65.0 - (days_to_stockout / 3.0) * 7.0  # 58..65
    elif days_to_stockout <= 7.0:
        stockout_pts = 58.0 - ((days_to_stockout - 3.0) / 4.0) * 16.0  # 42..58
    elif days_to_stockout < 14.0:
        stockout_pts = 42.0 - ((days_to_stockout - 7.0) / 7.0) * 24.0  # 18..42
    elif days_to_stockout < 28.0:
        stockout_pts = 18.0 * (1.0 - (days_to_stockout - 14.0) / 14.0)  # 0..18
    else:
        stockout_pts = 0.0

    # 2. Expiry waste component (0..22)
    expiry_pts = 0.0
    if estimated_units_wasted > 0:
        waste_ratio = min(1.0, estimated_units_wasted / max(current_stock, 1))
        expiry_pts = min(22.0, 8.0 + 14.0 * max(waste_ratio, min(1.0, estimated_units_wasted / 25.0)))

    # 3. Criticality bonus when any risk exists (0..18)
    has_risk = (days_to_stockout is not None and days_to_stockout < 14.0) or estimated_units_wasted > 0
    crit_map = {"essential": 18.0, "high": 11.0, "normal": 5.0}
    crit_pts = crit_map.get(criticality, 5.0) if has_risk else 0.0

    score = round(min(100.0, max(0.0, stockout_pts + expiry_pts + crit_pts)), 1)
    if score >= 65.0:
        severity = "critical"
    elif score >= 40.0:
        severity = "high"
    elif score >= 18.0:
        severity = "medium"
    else:
        severity = "low"
    return score, severity


def analyze_batches(
    db: Session,
    dataset: str = "demo",
    facility_id: str | None = None,
    medicine_id: str | None = None,
    at_risk_only: bool = False,
    demand_multiplier: float = 1.0,
    reference_date: date | None = None,
    forecasts: list[StockoutForecastOut] | None = None,
) -> list[BatchExpiryOut]:
    """Project FEFO batch consumption against expiry dates and flag wastage risk."""
    anchor_date = _resolve_anchor_date(db, dataset, reference_date)

    if forecasts is None:
        forecasts = forecast_all_pairs(
            db=db,
            dataset=dataset,
            facility_id=facility_id,
            medicine_id=medicine_id,
            demand_multiplier=demand_multiplier,
            reference_date=anchor_date,
            include_series=False,
        )
    demand_by_pair = {
        (f.facility_id, f.medicine_id): f.forecast_daily_demand for f in forecasts
    }

    facilities = {
        f.id: f
        for f in db.query(Facility).filter(Facility.dataset == dataset).all()
    }
    medicines = {
        m.id: m
        for m in db.query(Medicine).filter(Medicine.dataset == dataset).all()
    }

    batch_q = db.query(Batch).filter(Batch.dataset == dataset)
    if facility_id:
        batch_q = batch_q.filter(Batch.facility_id == facility_id)
    if medicine_id:
        batch_q = batch_q.filter(Batch.medicine_id == medicine_id)
    batches = batch_q.order_by(Batch.expiry_date, Batch.received_date, Batch.id).all()

    grouped: dict[tuple[str, str], list[Batch]] = defaultdict(list)
    for b in batches:
        grouped[(b.facility_id, b.medicine_id)].append(b)

    results: list[BatchExpiryOut] = []
    for (fac_id, med_id), pair_batches in grouped.items():
        fac = facilities.get(fac_id)
        med = medicines.get(med_id)
        if not fac or not med:
            continue

        daily_demand = demand_by_pair.get((fac_id, med_id), 0.0)
        day_cursor = 0.0

        for b in pair_batches:
            days_left = (b.expiry_date - anchor_date).days
            if days_left <= 0:
                wasted = b.quantity
                consumed = 0
            elif daily_demand <= 1e-6:
                wasted = b.quantity
                consumed = 0
            else:
                active_window = max(0.0, float(days_left) - day_cursor)
                max_consumable = active_window * daily_demand
                consumed_float = min(float(b.quantity), max_consumable)
                wasted_float = max(0.0, float(b.quantity) - consumed_float)
                wasted = max(0, min(b.quantity, int(round(wasted_float))))
                consumed = b.quantity - wasted
                day_cursor += consumed_float / daily_demand

            risk, action, detail = _classify_expiry_risk_and_action(
                days_until_expiry=days_left,
                quantity=b.quantity,
                estimated_wasted=wasted,
                medicine_unit=med.unit,
            )

            if at_risk_only and risk == "safe":
                continue

            results.append(
                BatchExpiryOut(
                    dataset=dataset,
                    batch_id=b.id,
                    batch_number=b.batch_number,
                    facility_id=fac.id,
                    facility_code=fac.code,
                    facility_name=fac.name,
                    medicine_id=med.id,
                    medicine_code=med.code,
                    medicine_name=med.name,
                    medicine_unit=med.unit,
                    criticality=med.criticality,
                    quantity=b.quantity,
                    received_date=b.received_date,
                    expiry_date=b.expiry_date,
                    days_until_expiry=days_left,
                    daily_demand_forecast=round(daily_demand, 2),
                    projected_units_consumed=consumed,
                    estimated_units_wasted=wasted,
                    estimated_value_at_risk=round(wasted * med.unit_price, 2),
                    expiry_risk=risk,
                    recommended_action=action,
                    recommendation_detail=detail,
                )
            )

    risk_order = {"expired": 0, "critical": 1, "at_risk": 2, "safe": 3}
    results.sort(
        key=lambda r: (
            risk_order.get(r.expiry_risk, 4),
            -r.estimated_units_wasted,
            r.days_until_expiry,
            r.facility_code,
            r.medicine_code,
        )
    )
    return results


def summarize_expiry_and_risk(
    db: Session,
    dataset: str = "demo",
    demand_multiplier: float = 1.0,
    reference_date: date | None = None,
) -> ExpirySummaryOut:
    """Aggregate expiry wastage metrics and compute 0-100 risk scores for all pairs."""
    anchor_date = _resolve_anchor_date(db, dataset, reference_date)
    forecasts = forecast_all_pairs(
        db=db,
        dataset=dataset,
        demand_multiplier=demand_multiplier,
        reference_date=anchor_date,
        include_series=False,
    )
    batch_rows = analyze_batches(
        db=db,
        dataset=dataset,
        demand_multiplier=demand_multiplier,
        reference_date=anchor_date,
        forecasts=forecasts,
    )

    waste_by_pair: dict[tuple[str, str], int] = defaultdict(int)
    near_exp_by_pair: dict[tuple[str, str], int] = defaultdict(int)
    by_action: dict[str, int] = defaultdict(int)

    at_risk_batches = 0
    wasted_batches = 0
    total_units_at_risk = 0
    total_value_at_risk = 0.0

    for row in batch_rows:
        by_action[row.recommended_action] += 1
        if row.expiry_risk != "safe":
            at_risk_batches += 1
            near_exp_by_pair[(row.facility_id, row.medicine_id)] += 1
        if row.estimated_units_wasted > 0:
            wasted_batches += 1
            total_units_at_risk += row.estimated_units_wasted
            total_value_at_risk += row.estimated_value_at_risk
            waste_by_pair[(row.facility_id, row.medicine_id)] += row.estimated_units_wasted

    pair_scores: list[PairRiskScoreOut] = []
    for f in forecasts:
        key = (f.facility_id, f.medicine_id)
        wasted = waste_by_pair.get(key, 0)
        near_exp = near_exp_by_pair.get(key, 0)
        score, severity = compute_pair_risk_score(
            days_to_stockout=f.days_to_stockout,
            criticality=f.criticality,
            estimated_units_wasted=wasted,
            current_stock=f.current_stock,
        )
        pair_scores.append(
            PairRiskScoreOut(
                dataset=dataset,
                facility_id=f.facility_id,
                facility_code=f.facility_code,
                facility_name=f.facility_name,
                medicine_id=f.medicine_id,
                medicine_code=f.medicine_code,
                medicine_name=f.medicine_name,
                criticality=f.criticality,
                current_stock=f.current_stock,
                days_to_stockout=f.days_to_stockout,
                stock_status=f.stock_status,
                estimated_units_wasted=wasted,
                near_expiry_batches=near_exp,
                risk_score=score,
                severity=severity,
            )
        )

    pair_scores.sort(
        key=lambda p: (
            -p.risk_score,
            p.days_to_stockout is None,
            p.days_to_stockout if p.days_to_stockout is not None else float("inf"),
        )
    )

    return ExpirySummaryOut(
        dataset=dataset,
        total_batches=len(batch_rows),
        at_risk_batches=at_risk_batches,
        wasted_batches=wasted_batches,
        total_units_at_risk=total_units_at_risk,
        total_value_at_risk=round(total_value_at_risk, 2),
        by_action=dict(by_action),
        pair_risk_scores=pair_scores,
    )
