from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models.schemas import BatchExpiryOut, ExpirySummaryOut
from backend.services.expiry import analyze_batches, summarize_expiry_and_risk

router = APIRouter(prefix="/api/expiry", tags=["expiry"])


@router.get("", response_model=list[BatchExpiryOut])
def list_batch_expiry(
    dataset: str = Query("demo", pattern="^(demo|network)$"),
    facility_id: str | None = None,
    medicine_id: str | None = None,
    at_risk_only: bool = False,
    demand_multiplier: float = Query(1.0, ge=0.25, le=3.0),
    db: Session = Depends(get_db),
):
    return analyze_batches(
        db=db,
        dataset=dataset,
        facility_id=facility_id,
        medicine_id=medicine_id,
        at_risk_only=at_risk_only,
        demand_multiplier=demand_multiplier,
    )


@router.get("/summary", response_model=ExpirySummaryOut)
def get_expiry_summary(
    dataset: str = Query("demo", pattern="^(demo|network)$"),
    demand_multiplier: float = Query(1.0, ge=0.25, le=3.0),
    db: Session = Depends(get_db),
):
    return summarize_expiry_and_risk(
        db=db,
        dataset=dataset,
        demand_multiplier=demand_multiplier,
    )
