"""Human-in-the-loop transfer proposal persistence, execution, and audit logging."""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy.orm import Session, joinedload

from backend.models.entities import AuditLog, Batch, Facility, Medicine, TransferProposal
from backend.models.schemas import TransferProposalOut
from backend.services.explain import (
    deserialize_explanation,
    explain_plan,
    serialize_explanation,
)
from backend.services.optimizer import build_optimizer_plan


class ProposalNotFoundError(Exception):
    pass


class ProposalStateError(Exception):
    pass


class ProposalValidationError(Exception):
    pass


def _record_audit(
    db: Session,
    *,
    dataset: str,
    proposal_id: str | None,
    action: str,
    actor_role: str,
    actor_name: str,
    details: str,
    previous_qty: int | None = None,
    new_qty: int | None = None,
) -> AuditLog:
    entry = AuditLog(
        dataset=dataset,
        proposal_id=proposal_id,
        action=action,
        actor_role=actor_role,
        actor_name=actor_name,
        details=details,
        previous_qty=previous_qty,
        new_qty=new_qty,
    )
    db.add(entry)
    return entry


def to_proposal_out(proposal: TransferProposal) -> TransferProposalOut:
    return TransferProposalOut(
        id=proposal.id,
        dataset=proposal.dataset,
        from_facility_id=proposal.from_facility_id,
        to_facility_id=proposal.to_facility_id,
        medicine_id=proposal.medicine_id,
        batch_id=proposal.batch_id,
        quantity=proposal.quantity,
        reason=proposal.reason,
        status=proposal.status,
        confidence=proposal.confidence,
        transit_days=proposal.transit_days,
        estimated_arrival_date=proposal.estimated_arrival_date,
        recipient_stockout_date=proposal.recipient_stockout_date,
        batch_expiry_date=proposal.batch_expiry_date,
        approved_by=proposal.approved_by,
        created_at=proposal.created_at,
        updated_at=proposal.updated_at,
        explanation=deserialize_explanation(proposal.explanation_json),
        audit_logs=proposal.audit_logs,
    )


def _load_proposal(db: Session, proposal_id: str) -> TransferProposal:
    proposal = (
        db.query(TransferProposal)
        .options(joinedload(TransferProposal.audit_logs))
        .filter(TransferProposal.id == proposal_id)
        .first()
    )
    if proposal is None:
        raise ProposalNotFoundError(f"Proposal '{proposal_id}' not found.")
    return proposal


def sync_proposals_from_plan(
    db: Session,
    *,
    dataset: str = "demo",
    medicine_id: str | None = None,
    demand_multiplier: float = 1.0,
    reference_date: date | None = None,
    actor_name: str = "Optimizer Engine",
    actor_role: str = "System",
) -> list[TransferProposalOut]:
    """Persist optimizer transfer recommendations as pending proposals if not already queued."""
    plan = build_optimizer_plan(
        db=db,
        dataset=dataset,
        medicine_id=medicine_id,
        demand_multiplier=demand_multiplier,
        reference_date=reference_date,
    )
    plan_expl = explain_plan(
        db=db,
        dataset=dataset,
        medicine_id=medicine_id,
        demand_multiplier=demand_multiplier,
        reference_date=reference_date,
        use_llm=False,
    )
    expl_by_idx = {item.decision_index: item for item in plan_expl.transfer_explanations}

    active_rows = (
        db.query(TransferProposal)
        .filter(
            TransferProposal.dataset == dataset,
            TransferProposal.status.in_(["pending", "approved"]),
        )
        .all()
    )
    existing_keys = {
        (row.from_facility_id, row.to_facility_id, row.medicine_id, row.batch_id)
        for row in active_rows
    }

    created_ids: list[str] = []
    for rec in plan.proposals:
        key = (rec.from_facility_id, rec.to_facility_id, rec.medicine_id, rec.batch_id)
        if key in existing_keys:
            continue

        proposal_id = f"prop-{dataset}-{uuid.uuid4().hex[:10]}"
        expl = expl_by_idx.get(rec.decision_index)
        proposal = TransferProposal(
            id=proposal_id,
            dataset=dataset,
            from_facility_id=rec.from_facility_id,
            to_facility_id=rec.to_facility_id,
            medicine_id=rec.medicine_id,
            batch_id=rec.batch_id,
            quantity=rec.quantity,
            reason=rec.reason,
            explanation_json=serialize_explanation(expl) if expl else None,
            status="pending",
            confidence=rec.confidence,
            transit_days=float(rec.transit_days or 0.5),
            estimated_arrival_date=rec.estimated_arrival_date,
            recipient_stockout_date=rec.recipient_stockout_date,
            batch_expiry_date=rec.batch_expiry_date,
        )
        db.add(proposal)
        db.flush()
        _record_audit(
            db,
            dataset=dataset,
            proposal_id=proposal.id,
            action="proposed",
            actor_role=actor_role,
            actor_name=actor_name,
            previous_qty=None,
            new_qty=rec.quantity,
            details=(
                f"Queued {rec.quantity} {rec.medicine_unit} of {rec.medicine_name} "
                f"from {rec.from_facility_code} to {rec.to_facility_code} ({rec.reason_code})."
            ),
        )
        existing_keys.add(key)
        created_ids.append(proposal.id)

    db.commit()
    return list_proposals(db, dataset=dataset, medicine_id=medicine_id)


def list_proposals(
    db: Session,
    *,
    dataset: str = "demo",
    status: str | None = None,
    medicine_id: str | None = None,
) -> list[TransferProposalOut]:
    q = (
        db.query(TransferProposal)
        .options(joinedload(TransferProposal.audit_logs))
        .filter(TransferProposal.dataset == dataset)
    )
    if status:
        q = q.filter(TransferProposal.status == status)
    if medicine_id:
        q = q.filter(TransferProposal.medicine_id == medicine_id)
    rows = q.order_by(TransferProposal.created_at.desc(), TransferProposal.id.asc()).all()
    return [to_proposal_out(row) for row in rows]


def get_proposal(db: Session, proposal_id: str) -> TransferProposalOut:
    return to_proposal_out(_load_proposal(db, proposal_id))


def edit_proposal_quantity(
    db: Session,
    proposal_id: str,
    *,
    quantity: int,
    actor_name: str,
    actor_role: str = "Pharmacist",
    note: str | None = None,
) -> TransferProposalOut:
    proposal = _load_proposal(db, proposal_id)
    if proposal.status not in ("pending", "approved"):
        raise ProposalStateError(
            f"Cannot edit quantity when proposal status is '{proposal.status}'."
        )
    if quantity <= 0:
        raise ProposalValidationError("Quantity must be greater than zero.")

    if proposal.batch_id:
        batch = db.get(Batch, proposal.batch_id)
        if batch is not None and quantity > batch.quantity:
            raise ProposalValidationError(
                f"Requested quantity ({quantity}) exceeds source batch stock ({batch.quantity})."
            )
    else:
        available = sum(
            b.quantity
            for b in db.query(Batch)
            .filter(
                Batch.dataset == proposal.dataset,
                Batch.facility_id == proposal.from_facility_id,
                Batch.medicine_id == proposal.medicine_id,
            )
            .all()
        )
        if quantity > available:
            raise ProposalValidationError(
                f"Requested quantity ({quantity}) exceeds available donor stock ({available})."
            )

    prev_qty = proposal.quantity
    proposal.quantity = quantity
    detail = f"Adjusted transfer quantity from {prev_qty} to {quantity}."
    if note:
        detail = f"{detail} Note: {note.strip()}"

    _record_audit(
        db,
        dataset=proposal.dataset,
        proposal_id=proposal.id,
        action="edited",
        actor_role=actor_role,
        actor_name=actor_name,
        previous_qty=prev_qty,
        new_qty=quantity,
        details=detail,
    )
    db.commit()
    return get_proposal(db, proposal.id)


def approve_proposal(
    db: Session,
    proposal_id: str,
    *,
    actor_name: str,
    actor_role: str = "Pharmacist",
    note: str | None = None,
) -> TransferProposalOut:
    proposal = _load_proposal(db, proposal_id)
    if proposal.status != "pending":
        raise ProposalStateError(
            f"Only 'pending' proposals can be approved (current status: '{proposal.status}')."
        )

    proposal.status = "approved"
    proposal.approved_by = actor_name
    detail = f"Approved transfer of {proposal.quantity} units for dispatch."
    if note:
        detail = f"{detail} Note: {note.strip()}"

    _record_audit(
        db,
        dataset=proposal.dataset,
        proposal_id=proposal.id,
        action="approved",
        actor_role=actor_role,
        actor_name=actor_name,
        previous_qty=proposal.quantity,
        new_qty=proposal.quantity,
        details=detail,
    )
    db.commit()
    return get_proposal(db, proposal.id)


def reject_proposal(
    db: Session,
    proposal_id: str,
    *,
    actor_name: str,
    actor_role: str = "Pharmacist",
    note: str | None = None,
) -> TransferProposalOut:
    proposal = _load_proposal(db, proposal_id)
    if proposal.status not in ("pending", "approved"):
        raise ProposalStateError(
            f"Cannot reject proposal with status '{proposal.status}'."
        )

    prev_qty = proposal.quantity
    proposal.status = "rejected"
    detail = f"Rejected transfer proposal ({prev_qty} units)."
    if note:
        detail = f"{detail} Reason: {note.strip()}"

    _record_audit(
        db,
        dataset=proposal.dataset,
        proposal_id=proposal.id,
        action="rejected",
        actor_role=actor_role,
        actor_name=actor_name,
        previous_qty=prev_qty,
        new_qty=0,
        details=detail,
    )
    db.commit()
    return get_proposal(db, proposal.id)


def execute_proposal(
    db: Session,
    proposal_id: str,
    *,
    actor_name: str,
    actor_role: str = "Admin",
    note: str | None = None,
) -> TransferProposalOut:
    """Execute an approved transfer by moving batch inventory in FEFO order."""
    proposal = _load_proposal(db, proposal_id)
    if proposal.status != "approved":
        raise ProposalStateError(
            f"Proposal must be 'approved' before execution (current status: '{proposal.status}')."
        )

    remaining = proposal.quantity
    moved_parts: list[tuple[Batch, int]] = []

    if proposal.batch_id:
        primary_batch = db.get(Batch, proposal.batch_id)
        if primary_batch is not None and primary_batch.quantity > 0:
            take = min(remaining, primary_batch.quantity)
            moved_parts.append((primary_batch, take))
            remaining -= take

    if remaining > 0:
        other_batches = (
            db.query(Batch)
            .filter(
                Batch.dataset == proposal.dataset,
                Batch.facility_id == proposal.from_facility_id,
                Batch.medicine_id == proposal.medicine_id,
                Batch.quantity > 0,
            )
            .order_by(Batch.expiry_date.asc(), Batch.id.asc())
            .all()
        )
        already_ids = {b.id for b, _ in moved_parts}
        for batch in other_batches:
            if batch.id in already_ids:
                continue
            if remaining <= 0:
                break
            take = min(remaining, batch.quantity)
            moved_parts.append((batch, take))
            remaining -= take

    if remaining > 0:
        raise ProposalValidationError(
            f"Insufficient donor inventory to execute transfer of {proposal.quantity} units."
        )

    to_fac = db.get(Facility, proposal.to_facility_id)
    med = db.get(Medicine, proposal.medicine_id)
    if to_fac is not None:
        dest_used = sum(
            b.quantity
            for b in db.query(Batch)
            .filter(Batch.dataset == proposal.dataset, Batch.facility_id == proposal.to_facility_id)
            .all()
        )
        if dest_used + proposal.quantity > to_fac.storage_capacity:
            raise ProposalValidationError(
                f"Recipient capacity exceeded ({dest_used + proposal.quantity}/{to_fac.storage_capacity})."
            )

    today = date.today()
    for src_batch, qty_moved in moved_parts:
        src_batch.quantity -= qty_moved
        dest_batch = Batch(
            id=f"trf-{uuid.uuid4().hex[:10]}",
            dataset=proposal.dataset,
            facility_id=proposal.to_facility_id,
            medicine_id=proposal.medicine_id,
            batch_number=f"{src_batch.batch_number}-TRF",
            quantity=qty_moved,
            expiry_date=src_batch.expiry_date,
            received_date=today,
        )
        db.add(dest_batch)
        if src_batch.quantity == 0:
            # Clear FK reference if this was the primary batch before deleting zero-stock row
            if proposal.batch_id == src_batch.id:
                proposal.batch_id = None
            db.delete(src_batch)

    proposal.status = "executed"
    med_label = med.name if med else proposal.medicine_id
    detail = (
        f"Executed transfer of {proposal.quantity} units ({med_label}) "
        f"from {proposal.from_facility_id} to {proposal.to_facility_id}."
    )
    if note:
        detail = f"{detail} Note: {note.strip()}"

    _record_audit(
        db,
        dataset=proposal.dataset,
        proposal_id=proposal.id,
        action="executed",
        actor_role=actor_role,
        actor_name=actor_name,
        previous_qty=proposal.quantity,
        new_qty=proposal.quantity,
        details=detail,
    )
    db.commit()
    return get_proposal(db, proposal.id)


def list_audit_logs(
    db: Session,
    *,
    dataset: str = "demo",
    proposal_id: str | None = None,
    action: str | None = None,
    limit: int = 100,
) -> list[AuditLog]:
    q = db.query(AuditLog).filter(AuditLog.dataset == dataset)
    if proposal_id:
        q = q.filter(AuditLog.proposal_id == proposal_id)
    if action:
        q = q.filter(AuditLog.action == action)
    return (
        q.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(limit)
        .all()
    )
