from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models.schemas import (
    OptimizerPlanOut,
    ProcurementRecommendationOut,
    TransferRecommendationOut,
)
from backend.services.optimizer import build_optimizer_plan

router = APIRouter(prefix="/api/optimizer", tags=["optimizer"])


def _plan(
    dataset: str,
    medicine_id: str | None,
    demand_multiplier: float,
    reference_date: date | None,
    db: Session,
) -> OptimizerPlanOut:
    return build_optimizer_plan(
        db=db,
        dataset=dataset,
        medicine_id=medicine_id,
        demand_multiplier=demand_multiplier,
        reference_date=reference_date,
    )


@router.get("/plan", response_model=OptimizerPlanOut)
def get_plan(
    dataset: str = Query("demo", pattern="^(demo|network)$"),
    medicine_id: str | None = None,
    demand_multiplier: float = Query(1.0, ge=0.25, le=3.0),
    reference_date: date | None = None,
    db: Session = Depends(get_db),
):
    return _plan(dataset, medicine_id, demand_multiplier, reference_date, db)


@router.get("/transfers", response_model=list[TransferRecommendationOut])
def list_transfers(
    dataset: str = Query("demo", pattern="^(demo|network)$"),
    medicine_id: str | None = None,
    include_rejected: bool = True,
    demand_multiplier: float = Query(1.0, ge=0.25, le=3.0),
    reference_date: date | None = None,
    db: Session = Depends(get_db),
):
    plan = _plan(dataset, medicine_id, demand_multiplier, reference_date, db)
    if include_rejected:
        return plan.proposals + plan.rejected
    return plan.proposals


@router.get("/procurement", response_model=list[ProcurementRecommendationOut])
def list_procurement(
    dataset: str = Query("demo", pattern="^(demo|network)$"),
    medicine_id: str | None = None,
    demand_multiplier: float = Query(1.0, ge=0.25, le=3.0),
    reference_date: date | None = None,
    db: Session = Depends(get_db),
):
    return _plan(dataset, medicine_id, demand_multiplier, reference_date, db).procurement
