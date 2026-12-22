from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.seed import seed_all
from backend.models.entities import (
    Batch,
    ConsumptionLog,
    Facility,
    FacilityDistance,
    Medicine,
)
from backend.models.schemas import (
    BatchOut,
    DatasetSummaryOut,
    DistanceOut,
    FacilityOut,
    MedicineOut,
)

router = APIRouter(prefix="/api", tags=["core"])


@router.get("/health")
def health_check():
    return {"status": "ok", "service": "MediSync AI"}


@router.post("/demo/reset")
def reset_demo_state(db: Session = Depends(get_db)):
    """Reset database to fresh seeded demo and network datasets."""
    summary = seed_all(db)
    return {"status": "reset", "summary": summary}


@router.get("/datasets/{dataset}/summary", response_model=DatasetSummaryOut)
def dataset_summary(dataset: str, db: Session = Depends(get_db)):
    total_units = (
        db.query(func.coalesce(func.sum(Batch.quantity), 0))
        .filter(Batch.dataset == dataset)
        .scalar()
    )
    return DatasetSummaryOut(
        dataset=dataset,
        facilities=db.query(Facility).filter(Facility.dataset == dataset).count(),
        medicines=db.query(Medicine).filter(Medicine.dataset == dataset).count(),
        batches=db.query(Batch).filter(Batch.dataset == dataset).count(),
        total_units=int(total_units or 0),
        consumption_logs=db.query(ConsumptionLog)
        .filter(ConsumptionLog.dataset == dataset)
        .count(),
        distances=db.query(FacilityDistance)
        .filter(FacilityDistance.dataset == dataset)
        .count(),
    )


@router.get("/facilities", response_model=list[FacilityOut])
def list_facilities(
    dataset: str = Query("demo", pattern="^(demo|network)$"),
    db: Session = Depends(get_db),
):
    return (
        db.query(Facility)
        .filter(Facility.dataset == dataset)
        .order_by(Facility.code)
        .all()
    )


@router.get("/medicines", response_model=list[MedicineOut])
def list_medicines(
    dataset: str = Query("demo", pattern="^(demo|network)$"),
    db: Session = Depends(get_db),
):
    return (
        db.query(Medicine)
        .filter(Medicine.dataset == dataset)
        .order_by(Medicine.code)
        .all()
    )


@router.get("/batches", response_model=list[BatchOut])
def list_batches(
    dataset: str = Query("demo", pattern="^(demo|network)$"),
    facility_id: str | None = None,
    medicine_id: str | None = None,
    db: Session = Depends(get_db),
):
    q = db.query(Batch).filter(Batch.dataset == dataset)
    if facility_id:
        q = q.filter(Batch.facility_id == facility_id)
    if medicine_id:
        q = q.filter(Batch.medicine_id == medicine_id)
    return q.order_by(Batch.expiry_date).all()


@router.get("/distances", response_model=list[DistanceOut])
def list_distances(
    dataset: str = Query("demo", pattern="^(demo|network)$"),
    db: Session = Depends(get_db),
):
    return (
        db.query(FacilityDistance)
        .filter(FacilityDistance.dataset == dataset)
        .all()
    )
