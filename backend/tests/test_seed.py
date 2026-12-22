from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker

from backend.api.health import reset_demo_state
from backend.database import Base
from backend.models.entities import (
    AuditLog,
    Batch,
    ConsumptionLog,
    Facility,
    FacilityDistance,
    Medicine,
    TransferProposal,
)
from backend.seed import seed_all


def test_seed_demo_and_network_datasets():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, future=True)

    with Session() as db:
        summary = seed_all(db)

        assert summary["demo"]["facilities"] == 3
        assert summary["demo"]["medicines"] == 3
        assert summary["demo"]["consumption_logs"] == 3 * 3 * 90
        assert summary["demo"]["distances"] == 6

        # Verify exact stock matrix for demo scenario:
        # Medicine X: A=5, B=100, C=20
        # Medicine Y: A=80, B=10, C=15
        # Medicine Z: A=20, B=15, C=120
        expected = {
            ("fac-a", "med-x"): 5,
            ("fac-b", "med-x"): 100,
            ("fac-c", "med-x"): 20,
            ("fac-a", "med-y"): 80,
            ("fac-b", "med-y"): 10,
            ("fac-c", "med-y"): 15,
            ("fac-a", "med-z"): 20,
            ("fac-b", "med-z"): 15,
            ("fac-c", "med-z"): 120,
        }
        for (fac_id, med_id), qty in expected.items():
            total = (
                db.query(func.sum(Batch.quantity))
                .filter(
                    Batch.dataset == "demo",
                    Batch.facility_id == fac_id,
                    Batch.medicine_id == med_id,
                )
                .scalar()
            )
            assert total == qty

        # Verify Facility A runs out of Medicine X in ~4 days
        avg_a_x = (
            db.query(func.avg(ConsumptionLog.units_used))
            .filter(
                ConsumptionLog.dataset == "demo",
                ConsumptionLog.facility_id == "fac-a",
                ConsumptionLog.medicine_id == "med-x",
            )
            .scalar()
        )
        assert 3.8 <= (5 / avg_a_x) <= 4.2

        # Verify network dataset scale (10-12 facilities, 15-20 medicines)
        assert summary["network"]["facilities"] == 12
        assert summary["network"]["medicines"] == 18
        assert summary["network"]["consumption_logs"] == 12 * 18 * 90
        assert summary["network"]["distances"] == 12 * 11


def test_reset_demo_state_clears_proposals_and_restores_seed():
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, future=True)

    with Session() as db:
        seed_all(db)
        db.add(
            TransferProposal(
                id="prop-temp-1",
                dataset="demo",
                from_facility_id="fac-b",
                to_facility_id="fac-a",
                medicine_id="med-x",
                quantity=10,
                reason="Test",
                status="pending",
            )
        )
        db.add(
            AuditLog(
                dataset="demo",
                proposal_id="prop-temp-1",
                action="proposed",
                actor_role="System",
                actor_name="Test",
                details="Temp",
            )
        )
        db.commit()

        result = reset_demo_state(db)
        assert result["status"] == "reset"
        assert result["summary"]["demo"]["facilities"] == 3
        assert db.query(TransferProposal).count() == 0
        assert db.query(AuditLog).count() == 0
