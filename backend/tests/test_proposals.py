"""Approval workflow, transfer execution, and audit log tests."""

from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import Base, get_db
from backend.main import app
from backend.models.entities import Batch
from backend.seed import seed_all
from backend.services.proposals import (
    ProposalStateError,
    ProposalValidationError,
    approve_proposal,
    edit_proposal_quantity,
    execute_proposal,
    list_audit_logs,
    list_proposals,
    reject_proposal,
    sync_proposals_from_plan,
)

ANCHOR = date(2026, 12, 10)


def _make_seeded_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, future=True)
    db = Session()
    seed_all(db, reference_date=ANCHOR)
    return db


def test_sync_edit_approve_execute_and_audit_trail():
    with _make_seeded_session() as db:
        synced = sync_proposals_from_plan(db, dataset="demo", reference_date=ANCHOR)
        assert len(synced) >= 3

        # Idempotent re-sync should not duplicate active pending proposals
        resynced = sync_proposals_from_plan(db, dataset="demo", reference_date=ANCHOR)
        assert len(resynced) == len(synced)

        target = next(
            p
            for p in synced
            if p.from_facility_id == "fac-b"
            and p.to_facility_id == "fac-a"
            and p.medicine_id == "med-x"
        )
        assert target.status == "pending"
        assert target.explanation is not None
        assert target.explanation.medicine_id == "med-x"

        # Cannot execute before approval
        with pytest.raises(ProposalStateError):
            execute_proposal(db, target.id, actor_name="Dr. Rao", actor_role="Admin")

        # Edit quantity and verify audit log
        edited = edit_proposal_quantity(
            db,
            target.id,
            quantity=12,
            actor_name="A. Sharma",
            actor_role="Pharmacist",
            note="Adjusted to 12 packs",
        )
        assert edited.quantity == 12

        # Approve
        approved = approve_proposal(
            db,
            target.id,
            actor_name="A. Sharma",
            actor_role="Pharmacist",
        )
        assert approved.status == "approved"
        assert approved.approved_by == "A. Sharma"

        # Record stock before execution
        donor_before = (
            db.query(func.sum(Batch.quantity))
            .filter(
                Batch.dataset == "demo",
                Batch.facility_id == "fac-b",
                Batch.medicine_id == "med-x",
            )
            .scalar()
        )
        recip_before = (
            db.query(func.sum(Batch.quantity))
            .filter(
                Batch.dataset == "demo",
                Batch.facility_id == "fac-a",
                Batch.medicine_id == "med-x",
            )
            .scalar()
        )

        # Execute transfer -> updates Batch inventory
        executed = execute_proposal(
            db,
            target.id,
            actor_name="M. Patel",
            actor_role="Admin",
        )
        assert executed.status == "executed"

        donor_after = (
            db.query(func.sum(Batch.quantity))
            .filter(
                Batch.dataset == "demo",
                Batch.facility_id == "fac-b",
                Batch.medicine_id == "med-x",
            )
            .scalar()
        )
        recip_after = (
            db.query(func.sum(Batch.quantity))
            .filter(
                Batch.dataset == "demo",
                Batch.facility_id == "fac-a",
                Batch.medicine_id == "med-x",
            )
            .scalar()
        )
        assert donor_after == donor_before - 12
        assert recip_after == recip_before + 12

        logs = list_audit_logs(db, dataset="demo", proposal_id=target.id)
        actions = [entry.action for entry in logs]
        assert actions == ["executed", "approved", "edited", "proposed"]
        edit_entry = next(entry for entry in logs if entry.action == "edited")
        assert edit_entry.previous_qty == target.quantity
        assert edit_entry.new_qty == 12


def test_reject_and_validation_guards():
    with _make_seeded_session() as db:
        synced = sync_proposals_from_plan(db, dataset="demo", reference_date=ANCHOR)
        prop = synced[0]

        with pytest.raises(ProposalValidationError):
            edit_proposal_quantity(
                db,
                prop.id,
                quantity=99999,
                actor_name="A. Sharma",
                actor_role="Pharmacist",
            )

        rejected = reject_proposal(
            db,
            prop.id,
            actor_name="A. Sharma",
            actor_role="Pharmacist",
            note="Courier unavailable",
        )
        assert rejected.status == "rejected"

        with pytest.raises(ProposalStateError):
            approve_proposal(db, prop.id, actor_name="A. Sharma", actor_role="Pharmacist")

        rejected_rows = list_proposals(db, dataset="demo", status="rejected")
        assert any(r.id == prop.id for r in rejected_rows)


def test_proposals_and_audit_api_endpoints():
    db = _make_seeded_session()

    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            sync_resp = client.post(
                "/api/proposals/sync",
                json={"dataset": "demo", "reference_date": ANCHOR.isoformat()},
            )
            assert sync_resp.status_code == 200
            rows = sync_resp.json()
            assert len(rows) >= 3
            pid = rows[0]["id"]

            qty_resp = client.patch(
                f"/api/proposals/{pid}/quantity",
                json={"quantity": 10, "actor_name": "Pharmacist Lee", "actor_role": "Pharmacist"},
            )
            assert qty_resp.status_code == 200
            assert qty_resp.json()["quantity"] == 10

            app_resp = client.post(
                f"/api/proposals/{pid}/approve",
                json={"actor_name": "Pharmacist Lee", "actor_role": "Pharmacist"},
            )
            assert app_resp.status_code == 200
            assert app_resp.json()["status"] == "approved"

            exec_resp = client.post(
                f"/api/proposals/{pid}/execute",
                json={"actor_name": "Admin Kim", "actor_role": "Admin"},
            )
            assert exec_resp.status_code == 200
            assert exec_resp.json()["status"] == "executed"

            audit_resp = client.get("/api/audit", params={"dataset": "demo", "proposal_id": pid})
            assert audit_resp.status_code == 200
            audit_rows = audit_resp.json()
            assert [r["action"] for r in audit_rows] == ["executed", "approved", "edited", "proposed"]
    finally:
        app.dependency_overrides.clear()
        db.close()
