"""Optimizer constraints, redistribution, and procurement."""

from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import Base, get_db
from backend.main import app
from backend.models.entities import Batch
from backend.seed import seed_all
from backend.services.optimizer.constraints import (
    SAFETY_STOCK_DAYS,
    ReasonCode,
    recipient_capacity_room,
    shipment_arrives_before_expiry,
    shipment_arrives_before_stockout,
    transferable_surplus,
)
from backend.services.optimizer.planner import (
    BatchInput,
    FacilityInput,
    PairInput,
    TransitInput,
    build_plan,
)
from backend.services.optimizer.procurement import (
    order_by,
    purchase_quantity,
    uncovered_safety_gap,
)
from backend.services.optimizer.service import build_optimizer_plan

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


def _pair(
    facility_id: str,
    *,
    code: str | None = None,
    stock: int = 100,
    daily: float = 1.0,
    days: float | None = 100.0,
    safety: int = 14,
    criticality: str = "essential",
    lead: int = 7,
    price: float = 10.0,
    confidence: str = "High",
) -> PairInput:
    stockout = None if days is None else ANCHOR + timedelta(days=int(round(days)))
    return PairInput(
        facility_id=facility_id,
        facility_code=code or facility_id[-1].upper(),
        facility_name=f"Facility {code or facility_id}",
        medicine_id="med",
        medicine_code="M",
        medicine_name="Medicine M",
        medicine_unit="units",
        criticality=criticality,
        current_stock=stock,
        forecast_daily_demand=daily,
        days_to_stockout=days,
        predicted_stockout_date=stockout,
        safety_stock_units=safety,
        confidence=confidence,
        supplier_lead_time_days=lead,
        unit_price=price,
    )


def _batch(
    batch_id: str,
    facility_id: str,
    qty: int,
    expiry: date,
) -> BatchInput:
    return BatchInput(
        batch_id=batch_id,
        batch_number=batch_id,
        facility_id=facility_id,
        medicine_id="med",
        quantity=qty,
        expiry_date=expiry,
    )


def _lane(origin: str, dest: str, days: float = 0.5) -> TransitInput:
    return TransitInput(
        from_facility_id=origin,
        to_facility_id=dest,
        distance_km=days * 400,
        transport_days=days,
    )


def _plan(**kwargs):
    kwargs.setdefault("dataset", "synthetic")
    kwargs.setdefault("anchor_date", ANCHOR)
    kwargs.setdefault("facilities", [])
    return build_plan(**kwargs)


def test_constraint_primitives():
    assert SAFETY_STOCK_DAYS == 14
    assert transferable_surplus(100, 14) == 86
    assert transferable_surplus(14, 14) == 0
    assert transferable_surplus(5, 14) == 0

    assert shipment_arrives_before_stockout(0.4, 4.0) is True
    assert shipment_arrives_before_stockout(4.0, 4.0) is False
    assert shipment_arrives_before_stockout(5.0, 4.0) is False

    assert shipment_arrives_before_expiry(0.5, 20) is True
    assert shipment_arrives_before_expiry(20, 20) is False
    assert shipment_arrives_before_expiry(1, 0) is False
    assert shipment_arrives_before_expiry(1, -3) is False

    assert recipient_capacity_room(480, 500) == 20
    assert recipient_capacity_room(500, 500) == 0
    assert recipient_capacity_room(530, 500) == 0


def test_purchase_quantity_and_order_by_date():
    # safety 14 + ceil(2 * 7 lead) - 10 on hand
    assert purchase_quantity(10, 2.0, 14, 7) == 18
    assert purchase_quantity(100, 2.0, 14, 7) == 0
    assert purchase_quantity(5, 0.0, 14, 7) == 0
    assert uncovered_safety_gap(10, 14) == 4
    assert uncovered_safety_gap(20, 14) == 0

    when, urgency = order_by(ANCHOR, 5, 2.0, 7)
    assert urgency == "immediate"
    assert when == ANCHOR

    # 20 / 2 = 10 days of cover, lead 7, slack 3 days
    when, urgency = order_by(ANCHOR, 20, 2.0, 7)
    assert urgency == "scheduled"
    assert when == ANCHOR + timedelta(days=3)


def test_rejects_arrival_after_stockout():
    plan = _plan(
        pairs=[
            _pair("donor", stock=80, days=80, safety=14),
            _pair("recv", stock=2, daily=2.0, days=1.0, safety=28),
        ],
        batches=[
            _batch("d1", "donor", 80, ANCHOR + timedelta(days=90)),
            _batch("r1", "recv", 2, ANCHOR + timedelta(days=90)),
        ],
        transits=[_lane("donor", "recv", days=5.0), _lane("recv", "donor", days=5.0)],
    )
    assert plan.proposals == []
    assert any(row.reason_code == ReasonCode.ARRIVES_AFTER_STOCKOUT for row in plan.rejected)
    assert all(row.reason for row in plan.rejected)
    shortfall = next(row for row in plan.procurement if row.facility_id == "recv")
    assert shortfall.uncovered_gap_units > 0
    assert shortfall.recommended_order_qty > 0
    assert shortfall.reason_code == ReasonCode.SHORTFALL
    assert shortfall.urgency == "immediate"
    assert shortfall.order_by_date == ANCHOR


def test_rejects_batch_that_expires_in_transit_and_uses_later_lot():
    plan = _plan(
        pairs=[
            _pair("donor", stock=60, days=60, safety=14),
            _pair("recv", stock=4, daily=2.0, days=20.0, safety=28),
        ],
        batches=[
            _batch("soon", "donor", 30, ANCHOR + timedelta(days=2)),
            _batch("later", "donor", 30, ANCHOR + timedelta(days=120)),
            _batch("r1", "recv", 4, ANCHOR + timedelta(days=90)),
        ],
        transits=[_lane("donor", "recv", days=5.0)],
    )
    assert len(plan.proposals) == 1
    assert plan.proposals[0].batch_id == "later"
    assert plan.proposals[0].arrives_before_expiry is True
    assert plan.proposals[0].arrives_before_stockout is True
    expired_alts = [row for row in plan.rejected if row.reason_code == ReasonCode.ARRIVES_AFTER_EXPIRY]
    assert expired_alts
    assert expired_alts[0].batch_id == "soon"
    assert "out of date" in expired_alts[0].reason


def test_rejects_when_recipient_has_no_storage_room():
    plan = _plan(
        pairs=[
            _pair("donor", stock=40, days=40, safety=14),
            _pair("recv", stock=3, daily=1.0, days=3.0, safety=14),
        ],
        batches=[
            _batch("d1", "donor", 40, ANCHOR + timedelta(days=90)),
            _batch("r1", "recv", 3, ANCHOR + timedelta(days=90)),
        ],
        transits=[_lane("donor", "recv", days=0.2)],
        facilities=[FacilityInput("recv", storage_capacity=3, storage_used=3)],
    )
    assert plan.proposals == []
    assert any(row.reason_code == ReasonCode.RECIPIENT_CAPACITY for row in plan.rejected)


def test_rejects_when_no_transport_lane_exists():
    plan = _plan(
        pairs=[
            _pair("donor", stock=40, days=40, safety=14),
            _pair("recv", stock=2, daily=1.0, days=2.0, safety=14),
        ],
        batches=[
            _batch("d1", "donor", 40, ANCHOR + timedelta(days=90)),
            _batch("r1", "recv", 2, ANCHOR + timedelta(days=90)),
        ],
        transits=[],
    )
    assert plan.proposals == []
    assert any(row.reason_code == ReasonCode.NO_ROUTE for row in plan.rejected)


def test_expired_stock_is_not_surplus_and_does_not_count_as_cover():
    plan = _plan(
        pairs=[
            _pair("donor", code="D", stock=30, days=30, safety=14),
            _pair("short", code="S", stock=2, daily=2.0, days=1.0, safety=28),
        ],
        batches=[
            _batch("expired", "donor", 20, ANCHOR - timedelta(days=3)),
            _batch("good", "donor", 10, ANCHOR + timedelta(days=90)),
            _batch("s1", "short", 2, ANCHOR + timedelta(days=90)),
        ],
        transits=[_lane("donor", "short", days=0.2), _lane("short", "donor", days=0.2)],
    )
    # 10 usable units is already under the 14-unit safety stock, so nothing moves.
    assert plan.proposals == []
    donor_buy = next(row for row in plan.procurement if row.facility_id == "donor")
    assert donor_buy.stock_after_transfers == 10
    assert donor_buy.uncovered_gap_units == 4
    assert donor_buy.recommended_order_qty > 0

    only_expired = _plan(
        pairs=[
            _pair("dead", code="D", stock=40, days=40, safety=14),
            _pair("short", code="S", stock=2, daily=2.0, days=1.0, safety=28),
            _pair("healthy", code="H", stock=80, days=80, safety=14),
        ],
        batches=[
            _batch("dead-lot", "dead", 40, ANCHOR - timedelta(days=5)),
            _batch("s1", "short", 2, ANCHOR + timedelta(days=90)),
            _batch("h1", "healthy", 80, ANCHOR + timedelta(days=90)),
        ],
        transits=[
            _lane("healthy", "short", days=0.3),
            _lane("healthy", "dead", days=0.3),
            _lane("dead", "short", days=0.3),
            _lane("dead", "healthy", days=0.3),
            _lane("short", "dead", days=0.3),
        ],
    )
    assert all(row.from_facility_id != "dead" for row in only_expired.proposals)
    expired_alts = [
        row
        for row in only_expired.rejected
        if row.from_facility_id == "dead" and row.reason_code == ReasonCode.BATCH_EXPIRED
    ]
    assert expired_alts
    assert "expired" in expired_alts[0].reason
    assert any(row.from_facility_id == "healthy" and row.to_facility_id == "short" for row in only_expired.proposals)


def test_fefo_and_shared_surplus_never_breach_safety_stock():
    plan = _plan(
        pairs=[
            _pair("donor", stock=30, days=30, safety=20),
            _pair("urgent", code="U", stock=1, daily=1.0, days=1.0, safety=14),
            _pair("later", code="L", stock=2, daily=1.0, days=2.0, safety=14),
        ],
        batches=[
            _batch("early", "donor", 15, ANCHOR + timedelta(days=25)),
            _batch("late", "donor", 15, ANCHOR + timedelta(days=200)),
            _batch("u1", "urgent", 1, ANCHOR + timedelta(days=80)),
            _batch("l1", "later", 2, ANCHOR + timedelta(days=80)),
        ],
        transits=[
            _lane("donor", "urgent", days=0.2),
            _lane("donor", "later", days=0.4),
        ],
    )
    shipped = sum(row.quantity for row in plan.proposals)
    assert shipped == 10  # 30 on hand - 20 safety
    assert plan.proposals[0].to_facility_id == "urgent"
    assert plan.proposals[0].batch_id == "early"
    assert all(row.donor_stock_after >= row.donor_safety_stock for row in plan.proposals)
    last = [row for row in plan.proposals if row.from_facility_id == "donor"][-1]
    assert last.donor_stock_after == 20
    assert any(row.reason_code == ReasonCode.DONOR_BELOW_SAFETY for row in plan.rejected)


def test_partial_capacity_caps_the_shipment():
    plan = _plan(
        pairs=[
            _pair("donor", stock=50, days=50, safety=14),
            _pair("recv", stock=2, daily=1.0, days=2.0, safety=14),
        ],
        batches=[
            _batch("d1", "donor", 50, ANCHOR + timedelta(days=90)),
            _batch("r1", "recv", 2, ANCHOR + timedelta(days=90)),
        ],
        transits=[_lane("donor", "recv", days=0.2)],
        facilities=[
            FacilityInput("donor", storage_capacity=200, storage_used=50),
            FacilityInput("recv", storage_capacity=10, storage_used=2),
        ],
    )
    assert len(plan.proposals) == 1
    assert plan.proposals[0].quantity == 8
    assert plan.proposals[0].respects_capacity is True
    buy = plan.procurement[0]
    assert buy.facility_id == "recv"
    assert buy.uncovered_gap_units > 0
    assert buy.reason_code == ReasonCode.SHORTFALL


def test_demo_moves_medicine_x_from_b_to_a_and_keeps_safety_stock():
    with _make_seeded_session() as db:
        plan = build_optimizer_plan(db, dataset="demo", reference_date=ANCHOR)

    assert plan.anchor_date == ANCHOR
    assert plan.safety_stock_days == 14
    x_to_a = [
        row
        for row in plan.proposals
        if row.medicine_code == "X" and row.from_facility_code == "B" and row.to_facility_code == "A"
    ]
    assert len(x_to_a) == 1
    move = x_to_a[0]
    assert move.quantity >= 13
    assert move.batch_number == "MX-B-2509"
    assert move.arrives_before_stockout is True
    assert move.arrives_before_expiry is True
    assert move.respects_safety_stock is True
    assert move.donor_stock_after >= move.donor_safety_stock
    assert move.estimated_arrival_date <= move.recipient_stockout_date
    assert move.estimated_arrival_date < move.batch_expiry_date
    assert move.reason
    assert "Facility A" in move.reason
    assert move.confidence

    y_from_a = [row for row in plan.proposals if row.medicine_code == "Y" and row.from_facility_code == "A"]
    assert {row.to_facility_code for row in y_from_a} >= {"B", "C"}
    assert all(row.batch_number == "MY-A-2510" for row in y_from_a)

    z_from_c = [row for row in plan.proposals if row.medicine_code == "Z" and row.from_facility_code == "C"]
    assert {row.to_facility_code for row in z_from_c} >= {"A", "B"}
    assert all(row.batch_number == "MZ-C-2510" for row in z_from_c)

    for row in plan.proposals:
        assert row.status == "proposed"
        assert row.quantity > 0
        assert row.donor_stock_after >= row.donor_safety_stock
        assert row.arrives_before_stockout and row.arrives_before_expiry
        assert row.respects_capacity
        assert row.reason

    donors = {(row.from_facility_code, row.medicine_code) for row in plan.proposals}
    assert ("A", "X") not in donors
    assert ("C", "X") not in donors
    assert ("B", "Y") not in donors
    assert ("C", "Y") not in donors
    assert ("A", "Z") not in donors
    assert ("B", "Z") not in donors

    rejected_keys = {(row.from_facility_code, row.to_facility_code, row.medicine_code, row.reason_code) for row in plan.rejected}
    assert ("C", "A", "X", ReasonCode.DONOR_BELOW_SAFETY) in rejected_keys
    assert ("A", "B", "Z", ReasonCode.DONOR_BELOW_SAFETY) in rejected_keys
    assert all(row.status == "rejected" and row.reason for row in plan.rejected)

    buy_x = next(row for row in plan.procurement if row.facility_code == "A" and row.medicine_code == "X")
    assert buy_x.recommended_order_qty > 0
    assert buy_x.order_by_date >= ANCHOR
    assert buy_x.supplier_lead_time_days == 7
    assert buy_x.reason

    ranks = [row.rank for row in plan.proposals]
    assert ranks == list(range(1, len(ranks) + 1))
    assert plan.proposals[0].score >= plan.proposals[-1].score


def test_network_plan_respects_constraints():
    with _make_seeded_session() as db:
        plan = build_optimizer_plan(db, dataset="network", reference_date=ANCHOR)
        batches = {
            batch.id: batch
            for batch in db.query(Batch).filter(Batch.dataset == "network").all()
        }

    assert plan.proposal_count == len(plan.proposals)
    assert plan.proposal_count > 0
    shipped: dict[str, int] = {}
    for row in plan.proposals:
        assert row.donor_stock_after >= row.donor_safety_stock
        assert row.arrives_before_stockout is True
        assert row.arrives_before_expiry is True
        assert row.quantity > 0
        assert row.reason
        shipped[row.batch_id] = shipped.get(row.batch_id, 0) + row.quantity
        assert row.batch_expiry_date > ANCHOR
    for batch_id, qty in shipped.items():
        assert qty <= batches[batch_id].quantity


def test_optimizer_api_endpoints():
    db = _make_seeded_session()

    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    try:
        client = TestClient(app)
        plan_resp = client.get("/api/optimizer/plan", params={"dataset": "demo"})
        assert plan_resp.status_code == 200
        body = plan_resp.json()
        assert body["proposal_count"] >= 1
        assert body["proposals"][0]["from_facility_code"] == "B"
        assert body["proposals"][0]["to_facility_code"] == "A"
        assert body["proposals"][0]["medicine_code"] == "X"

        transfers = client.get(
            "/api/optimizer/transfers",
            params={"dataset": "demo", "include_rejected": False, "medicine_id": "med-x"},
        )
        assert transfers.status_code == 200
        rows = transfers.json()
        assert rows
        assert all(row["medicine_id"] == "med-x" and row["status"] == "proposed" for row in rows)

        rejected = client.get(
            "/api/optimizer/transfers",
            params={"dataset": "demo", "include_rejected": True, "medicine_id": "med-x"},
        )
        assert any(row["status"] == "rejected" for row in rejected.json())

        procurement = client.get("/api/optimizer/procurement", params={"dataset": "demo"})
        assert procurement.status_code == 200
        assert any(row["facility_code"] == "A" and row["medicine_code"] == "X" for row in procurement.json())
    finally:
        app.dependency_overrides.clear()
        db.close()
