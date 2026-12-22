from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import Base, get_db
from backend.main import app
from backend.models.entities import Batch
from backend.seed import seed_all
from backend.services.expiry import (
    analyze_batches,
    compute_pair_risk_score,
    summarize_expiry_and_risk,
)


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
    seed_all(db, reference_date=date(2026, 12, 10))
    return db


def test_demo_fefo_expiry_wastage_and_actions():
    with _make_seeded_session() as db:
        rows = analyze_batches(db, dataset="demo")
        by_batch = {r.batch_id: r for r in rows}

        # Facility B, Medicine X: 1.0/day; batch 1 (35 units in 20d) -> 20 consumed, 15 wasted
        b_x1 = by_batch["demo-bat-x-b1"]
        assert b_x1.projected_units_consumed == 20
        assert b_x1.estimated_units_wasted == 15
        assert b_x1.expiry_risk == "critical"
        assert b_x1.recommended_action == "transfer"

        # Batch 2 (35 units in 45d) starts at day 20 -> 25d window -> 25 consumed, 10 wasted
        b_x2 = by_batch["demo-bat-x-b2"]
        assert b_x2.projected_units_consumed == 25
        assert b_x2.estimated_units_wasted == 10

        # Batch 3 (30 units in 180d) starts at day 45 -> finishes at day 75 -> 0 wasted
        b_x3 = by_batch["demo-bat-x-b3"]
        assert b_x3.estimated_units_wasted == 0
        assert b_x3.expiry_risk == "safe"

        # Facility A, Medicine Y: 1.5/day; batch 1 (45 units in 22d) -> 33 consumed, 12 wasted
        a_y1 = by_batch["demo-bat-y-a1"]
        assert a_y1.projected_units_consumed == 33
        assert a_y1.estimated_units_wasted == 12
        assert a_y1.recommended_action == "transfer"

        # Facility C, Medicine Z: 2.0/day; batch 1 (50 units in 18d) -> 36 consumed, 14 wasted
        c_z1 = by_batch["demo-bat-z-c1"]
        assert c_z1.projected_units_consumed == 36
        assert c_z1.estimated_units_wasted == 14
        assert c_z1.recommended_action == "transfer"


def test_discount_redistribute_and_quarantine_actions():
    with _make_seeded_session() as db:
        # Force a very short-expiry batch (<= 14d) with wastage and an expired batch
        b_short = db.get(Batch, "demo-bat-x-b1")
        assert b_short is not None
        b_short.expiry_date = date(2026, 12, 10) + timedelta(days=10)

        b_exp = db.get(Batch, "demo-bat-y-a1")
        assert b_exp is not None
        b_exp.expiry_date = date(2026, 12, 10) - timedelta(days=2)
        db.commit()

        rows = analyze_batches(db, dataset="demo", reference_date=date(2026, 12, 10))
        by_batch = {r.batch_id: r for r in rows}

        assert by_batch["demo-bat-x-b1"].recommended_action == "discount_redistribute"
        assert by_batch["demo-bat-y-a1"].expiry_risk == "expired"
        assert by_batch["demo-bat-y-a1"].recommended_action == "quarantine"
        assert by_batch["demo-bat-y-a1"].estimated_units_wasted == 45


def test_pair_risk_score_and_expiry_summary():
    with _make_seeded_session() as db:
        summary = summarize_expiry_and_risk(db, dataset="demo")
        assert summary.total_batches == 13
        assert summary.wasted_batches == 4
        assert summary.total_units_at_risk == 15 + 10 + 12 + 14  # 51 units
        assert summary.total_value_at_risk > 0
        assert len(summary.pair_risk_scores) == 9

        # Most urgent pair should be Facility A / Medicine X
        top = summary.pair_risk_scores[0]
        assert top.facility_id == "fac-a"
        assert top.medicine_id == "med-x"
        assert top.risk_score >= 65.0
        assert top.severity == "critical"

        # Monotonicity sanity check
        high_score, _ = compute_pair_risk_score(3.0, "essential", 0, 5)
        low_score, _ = compute_pair_risk_score(40.0, "normal", 0, 100)
        assert high_score > low_score


def test_expiry_api_endpoints_demo_and_network():
    db = _make_seeded_session()

    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    try:
        client = TestClient(app)

        resp = client.get("/api/expiry", params={"dataset": "demo", "at_risk_only": True})
        assert resp.status_code == 200
        at_risk = resp.json()
        assert len(at_risk) >= 4
        assert all(item["expiry_risk"] != "safe" for item in at_risk)

        sum_resp = client.get("/api/expiry/summary", params={"dataset": "network"})
        assert sum_resp.status_code == 200
        net_sum = sum_resp.json()
        assert net_sum["total_batches"] > 200
        assert net_sum["at_risk_batches"] > 0
        assert net_sum["total_units_at_risk"] > 0
        assert len(net_sum["pair_risk_scores"]) == 12 * 18
    finally:
        app.dependency_overrides.clear()
        db.close()
