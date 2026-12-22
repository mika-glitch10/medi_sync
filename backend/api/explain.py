from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models.schemas import (
    AssistantQueryIn,
    AssistantResponseOut,
    PairExplanationOut,
    PlanExplanationOut,
    TransferExplanationOut,
)
from backend.services.explain import (
    answer_supply_chain_question,
    explain_pair,
    explain_plan,
    explain_single_transfer,
)

router = APIRouter(prefix="/api/explain", tags=["explain"])


@router.get("/plan", response_model=PlanExplanationOut)
def get_plan_explanation(
    dataset: str = Query("demo", pattern="^(demo|network)$"),
    medicine_id: str | None = None,
    demand_multiplier: float = Query(1.0, ge=0.25, le=3.0),
    reference_date: date | None = None,
    use_llm: bool = False,
    db: Session = Depends(get_db),
):
    return explain_plan(
        db=db,
        dataset=dataset,
        medicine_id=medicine_id,
        demand_multiplier=demand_multiplier,
        reference_date=reference_date,
        use_llm=use_llm,
    )


@router.get("/transfer/{decision_index}", response_model=TransferExplanationOut)
def get_transfer_explanation(
    decision_index: int,
    dataset: str = Query("demo", pattern="^(demo|network)$"),
    medicine_id: str | None = None,
    demand_multiplier: float = Query(1.0, ge=0.25, le=3.0),
    reference_date: date | None = None,
    use_llm: bool = False,
    db: Session = Depends(get_db),
):
    result = explain_single_transfer(
        db=db,
        decision_index=decision_index,
        dataset=dataset,
        medicine_id=medicine_id,
        demand_multiplier=demand_multiplier,
        reference_date=reference_date,
        use_llm=use_llm,
    )
    if result is None:
        raise HTTPException(
            status_code=404,
            detail=f"No transfer decision with decision_index={decision_index} in dataset={dataset}",
        )
    return result


@router.get("/pair/{facility_id}/{medicine_id}", response_model=PairExplanationOut)
def get_pair_explanation(
    facility_id: str,
    medicine_id: str,
    dataset: str = Query("demo", pattern="^(demo|network)$"),
    demand_multiplier: float = Query(1.0, ge=0.25, le=3.0),
    reference_date: date | None = None,
    use_llm: bool = False,
    db: Session = Depends(get_db),
):
    result = explain_pair(
        db=db,
        facility_id=facility_id,
        medicine_id=medicine_id,
        dataset=dataset,
        demand_multiplier=demand_multiplier,
        reference_date=reference_date,
        use_llm=use_llm,
    )
    if result is None:
        raise HTTPException(
            status_code=404,
            detail=f"No explanation found for facility={facility_id}, medicine={medicine_id} in dataset={dataset}",
        )
    return result


@router.post("/ask", response_model=AssistantResponseOut)
def ask_assistant(
    payload: AssistantQueryIn,
    db: Session = Depends(get_db),
):
    return answer_supply_chain_question(db=db, query=payload)
