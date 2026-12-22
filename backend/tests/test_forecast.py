from datetime import date, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.database import Base, get_db
from backend.main import app
from backend.seed import seed_all
from backend.services.forecast import forecast_all_pairs, forecast_facility_medicine, forecast_series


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


def test_demo_stockout_predictions():
    with _make_seeded_session() as db:
        rows = forecast_all_pairs(db, dataset="demo")
        assert len(rows) == 9
        by_pair = {(r.facility_id, r.medicine_id): r for r in rows}

        a_x = by_pair[("fac-a", "med-x")]
        assert a_x.current_stock == 5
        assert 3.5 <= a_x.days_to_stockout <= 4.5
        assert a_x.stock_status == "critical"
        assert a_x.predicted_stockout_date is not None
        assert a_x.days_to_stockout_low <= a_x.days_to_stockout <= a_x.days_to_stockout_high

        b_x = by_pair[("fac-b", "med-x")]
        assert b_x.current_stock == 100
        assert b_x.days_to_stockout >= 90.0
        assert b_x.stock_status == "surplus"

        b_y = by_pair[("fac-b", "med-y")]
        assert b_y.current_stock == 10
        assert 4.5 <= b_y.days_to_stockout <= 5.5
        assert b_y.stock_status == "critical"

        b_z = by_pair[("fac-b", "med-z")]
        assert b_z.current_stock == 15
        assert 5.5 <= b_z.days_to_stockout <= 6.5
        assert b_z.stock_status == "critical"

        # Demand spike multiplier increases demand and shortens days to stockout
        a_x_spike = forecast_facility_medicine(
            db, dataset="demo", facility_id="fac-a", medicine_id="med-x", demand_multiplier=1.5
        )
        assert a_x_spike is not None
        assert a_x_spike.days_to_stockout < a_x.days_to_stockout


def test_network_forecast_uses_holt_winters_and_confidence_bands():
    with _make_seeded_session() as db:
        rows = forecast_all_pairs(db, dataset="network")
        assert len(rows) == 12 * 18
        assert any(r.model_used == "holt_winters" for r in rows)
        assert any(r.stock_status == "critical" for r in rows)

        detail = forecast_facility_medicine(
            db, dataset="network", facility_id="nfac-01", medicine_id="nmed-01", horizon_days=21, history_days=14
        )
        assert detail is not None
        hist_pts = [p for p in detail.series if p.actual is not None]
        fc_pts = [p for p in detail.series if p.predicted is not None]
        assert len(hist_pts) == 14
        assert len(fc_pts) == 21
        for p in fc_pts:
            assert p.lower <= p.predicted <= p.upper


def test_short_series_falls_back_to_moving_average():
    start = date(2026, 12, 1)
    dates = [start + timedelta(days=i) for i in range(4)]
    values = [2.0, 4.0, 3.0, 3.0]
    res = forecast_series(dates, values, horizon_days=10)
    assert res.model_used == "moving_average"
    assert res.confidence == "Low"
    assert len(res.predicted) == 10
    assert all(p == 3.0 for p in res.predicted)


def test_forecast_api_endpoints():
    db = _make_seeded_session()

    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    try:
        client = TestClient(app)
        resp = client.get("/api/forecast", params={"dataset": "demo"})
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 9
        # Sorted most urgent first -> fac-a / med-x should be first
        assert data[0]["facility_id"] == "fac-a"
        assert data[0]["medicine_id"] == "med-x"

        stockouts_resp = client.get("/api/forecast/stockouts", params={"dataset": "demo", "within_days": 7})
        assert stockouts_resp.status_code == 200
        stockouts = stockouts_resp.json()
        assert len(stockouts) >= 3

        pair_resp = client.get("/api/forecast/fac-a/med-x", params={"dataset": "demo"})
        assert pair_resp.status_code == 200
        pair = pair_resp.json()
        assert len(pair["series"]) == 60  # 30 history + 30 forecast

        missing = client.get("/api/forecast/fac-nope/med-x", params={"dataset": "demo"})
        assert missing.status_code == 404
    finally:
        app.dependency_overrides.clear()
        db.close()
