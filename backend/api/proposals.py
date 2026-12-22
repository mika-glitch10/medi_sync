from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models.schemas import (
    AuditLogOut,
    ProposalActionIn,
    ProposalEditQtyIn,
    ProposalSyncIn,
    TransferProposalOut,
)
from backend.services.proposals import (
    ProposalNotFoundError,
    ProposalStateError,
    ProposalValidationError,
    approve_proposal,
    edit_proposal_quantity,
    execute_proposal,
    get_proposal,
    list_audit_logs,
    list_proposals,
    reject_proposal,
    sync_proposals_from_plan,
)

router = APIRouter(prefix="/api", tags=["proposals"])


def _handle_error(exc: Exception) -> HTTPException:
    if isinstance(exc, ProposalNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, ProposalStateError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, ProposalValidationError):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail=str(exc))


@router.get("/proposals", response_model=list[TransferProposalOut])
def get_proposals_list(
    dataset: str = Query("demo", pattern="^(demo|network)$"),
    status: str | None = Query(None, pattern="^(pending|approved|rejected|executed)$"),
    medicine_id: str | None = None,
    db: Session = Depends(get_db),
):
    return list_proposals(db, dataset=dataset, status=status, medicine_id=medicine_id)


@router.post("/proposals/sync", response_model=list[TransferProposalOut])
def sync_proposals(
    payload: ProposalSyncIn,
    db: Session = Depends(get_db),
):
    return sync_proposals_from_plan(
        db,
        dataset=payload.dataset,
        medicine_id=payload.medicine_id,
        demand_multiplier=payload.demand_multiplier,
        reference_date=payload.reference_date,
        actor_name=payload.actor_name,
        actor_role=payload.actor_role,
    )


@router.get("/proposals/{proposal_id}", response_model=TransferProposalOut)
def get_single_proposal(proposal_id: str, db: Session = Depends(get_db)):
    try:
        return get_proposal(db, proposal_id)
    except ProposalNotFoundError as exc:
        raise _handle_error(exc) from exc


@router.patch("/proposals/{proposal_id}/quantity", response_model=TransferProposalOut)
def update_proposal_quantity(
    proposal_id: str,
    payload: ProposalEditQtyIn,
    db: Session = Depends(get_db),
):
    try:
        return edit_proposal_quantity(
            db,
            proposal_id,
            quantity=payload.quantity,
            actor_name=payload.actor_name,
            actor_role=payload.actor_role,
            note=payload.note,
        )
    except (ProposalNotFoundError, ProposalStateError, ProposalValidationError) as exc:
        raise _handle_error(exc) from exc


@router.post("/proposals/{proposal_id}/approve", response_model=TransferProposalOut)
def approve_single_proposal(
    proposal_id: str,
    payload: ProposalActionIn,
    db: Session = Depends(get_db),
):
    try:
        return approve_proposal(
            db,
            proposal_id,
            actor_name=payload.actor_name,
            actor_role=payload.actor_role,
            note=payload.note,
        )
    except (ProposalNotFoundError, ProposalStateError, ProposalValidationError) as exc:
        raise _handle_error(exc) from exc


@router.post("/proposals/{proposal_id}/reject", response_model=TransferProposalOut)
def reject_single_proposal(
    proposal_id: str,
    payload: ProposalActionIn,
    db: Session = Depends(get_db),
):
    try:
        return reject_proposal(
            db,
            proposal_id,
            actor_name=payload.actor_name,
            actor_role=payload.actor_role,
            note=payload.note,
        )
    except (ProposalNotFoundError, ProposalStateError, ProposalValidationError) as exc:
        raise _handle_error(exc) from exc


@router.post("/proposals/{proposal_id}/execute", response_model=TransferProposalOut)
def execute_single_proposal(
    proposal_id: str,
    payload: ProposalActionIn,
    db: Session = Depends(get_db),
):
    try:
        return execute_proposal(
            db,
            proposal_id,
            actor_name=payload.actor_name,
            actor_role=payload.actor_role,
            note=payload.note,
        )
    except (ProposalNotFoundError, ProposalStateError, ProposalValidationError) as exc:
        raise _handle_error(exc) from exc


@router.get("/audit", response_model=list[AuditLogOut])
def get_audit_log_entries(
    dataset: str = Query("demo", pattern="^(demo|network)$"),
    proposal_id: str | None = None,
    action: str | None = Query(
        None, pattern="^(proposed|approved|rejected|edited|executed)$"
    ),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    return list_audit_logs(
        db,
        dataset=dataset,
        proposal_id=proposal_id,
        action=action,
        limit=limit,
    )
