"""Load forecast, batches, and lanes, then run the redistribution planner."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.models.entities import Batch, ConsumptionLog, Facility, FacilityDistance, Medicine
from backend.models.schemas import OptimizerPlanOut
from backend.services.forecast import forecast_all_pairs
from backend.services.optimizer.constraints import SAFETY_STOCK_DAYS
from backend.services.optimizer.planner import (
    BatchInput,
    FacilityInput,
    PairInput,
    TransitInput,
    build_plan,
)


def resolve_anchor_date(db: Session, dataset: str, reference_date: date | None) -> date:
    if reference_date is not None:
        return reference_date
    max_log_date = (
        db.query(func.max(ConsumptionLog.date))
        .filter(ConsumptionLog.dataset == dataset)
        .scalar()
    )
    return (max_log_date + timedelta(days=1)) if max_log_date else date.today()


def build_optimizer_plan(
    db: Session,
    dataset: str = "demo",
    medicine_id: str | None = None,
    demand_multiplier: float = 1.0,
    reference_date: date | None = None,
    safety_days: int = SAFETY_STOCK_DAYS,
) -> OptimizerPlanOut:
    anchor = resolve_anchor_date(db, dataset, reference_date)
    forecasts = forecast_all_pairs(
        db=db,
        dataset=dataset,
        medicine_id=medicine_id,
        demand_multiplier=demand_multiplier,
        reference_date=anchor,
        include_series=False,
    )
    facilities = db.query(Facility).filter(Facility.dataset == dataset).all()
    batch_rows = db.query(Batch).filter(Batch.dataset == dataset).all()
    distances = db.query(FacilityDistance).filter(FacilityDistance.dataset == dataset).all()
    medicines = {
        med.id: med
        for med in db.query(Medicine).filter(Medicine.dataset == dataset).all()
    }

    used: dict[str, int] = defaultdict(int)
    for batch in batch_rows:
        used[batch.facility_id] += int(batch.quantity)

    pairs = [
        PairInput(
            facility_id=row.facility_id,
            facility_code=row.facility_code,
            facility_name=row.facility_name,
            medicine_id=row.medicine_id,
            medicine_code=row.medicine_code,
            medicine_name=row.medicine_name,
            medicine_unit=row.medicine_unit,
            criticality=row.criticality,
            current_stock=row.current_stock,
            forecast_daily_demand=row.forecast_daily_demand,
            days_to_stockout=row.days_to_stockout,
            predicted_stockout_date=row.predicted_stockout_date,
            safety_stock_units=row.safety_stock_units,
            confidence=row.confidence,
            supplier_lead_time_days=row.supplier_lead_time_days,
            unit_price=float(medicines[row.medicine_id].unit_price)
            if row.medicine_id in medicines
            else 0.0,
        )
        for row in forecasts
    ]
    lot_inputs = [
        BatchInput(
            batch_id=batch.id,
            batch_number=batch.batch_number,
            facility_id=batch.facility_id,
            medicine_id=batch.medicine_id,
            quantity=int(batch.quantity),
            expiry_date=batch.expiry_date,
        )
        for batch in batch_rows
        if medicine_id is None or batch.medicine_id == medicine_id
    ]
    facility_inputs = [
        FacilityInput(
            facility_id=fac.id,
            storage_capacity=int(fac.storage_capacity),
            storage_used=int(used.get(fac.id, 0)),
        )
        for fac in facilities
    ]
    transit_inputs = [
        TransitInput(
            from_facility_id=row.from_facility_id,
            to_facility_id=row.to_facility_id,
            distance_km=float(row.distance_km),
            transport_days=float(row.transport_days),
        )
        for row in distances
    ]
    return build_plan(
        dataset=dataset,
        anchor_date=anchor,
        pairs=pairs,
        batches=lot_inputs,
        transits=transit_inputs,
        facilities=facility_inputs,
        safety_days=safety_days,
    )
