from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models.schemas import StockoutForecastOut
from backend.services.forecast import forecast_all_pairs, forecast_facility_medicine

router = APIRouter(prefix="/api/forecast", tags=["forecast"])


@router.get("", response_model=list[StockoutForecastOut])
def list_forecasts(
    dataset: str = Query("demo", pattern="^(demo|network)$"),
    facility_id: str | None = None,
    medicine_id: str | None = None,
    horizon_days: int = Query(30, ge=7, le=90),
    history_days: int = Query(30, ge=7, le=90),
    include_series: bool = False,
    demand_multiplier: float = Query(1.0, ge=0.25, le=3.0),
    db: Session = Depends(get_db),
):
    return forecast_all_pairs(
        db=db,
        dataset=dataset,
        facility_id=facility_id,
        medicine_id=medicine_id,
        horizon_days=horizon_days,
        history_days=history_days,
        demand_multiplier=demand_multiplier,
        include_series=include_series,
    )


@router.get("/stockouts", response_model=list[StockoutForecastOut])
def list_at_risk_stockouts(
    dataset: str = Query("demo", pattern="^(demo|network)$"),
    within_days: float = Query(14.0, ge=1.0, le=90.0),
    horizon_days: int = Query(30, ge=7, le=90),
    demand_multiplier: float = Query(1.0, ge=0.25, le=3.0),
    db: Session = Depends(get_db),
):
    all_rows = forecast_all_pairs(
        db=db,
        dataset=dataset,
        horizon_days=horizon_days,
        demand_multiplier=demand_multiplier,
        include_series=False,
    )
    return [
        row
        for row in all_rows
        if row.days_to_stockout is not None and row.days_to_stockout <= within_days
    ]


@router.get("/{facility_id}/{medicine_id}", response_model=StockoutForecastOut)
def get_pair_forecast(
    facility_id: str,
    medicine_id: str,
    dataset: str = Query("demo", pattern="^(demo|network)$"),
    horizon_days: int = Query(30, ge=7, le=90),
    history_days: int = Query(30, ge=7, le=90),
    demand_multiplier: float = Query(1.0, ge=0.25, le=3.0),
    db: Session = Depends(get_db),
):
    result = forecast_facility_medicine(
        db=db,
        dataset=dataset,
        facility_id=facility_id,
        medicine_id=medicine_id,
        horizon_days=horizon_days,
        history_days=history_days,
        demand_multiplier=demand_multiplier,
    )
    if result is None:
        raise HTTPException(
            status_code=404,
            detail=f"No forecast found for facility={facility_id}, medicine={medicine_id} in dataset={dataset}",
        )
    return result
