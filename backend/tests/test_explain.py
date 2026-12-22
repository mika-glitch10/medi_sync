"""Explainability and supply-chain Q&A assistant tests."""

from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.config import settings
from backend.database import Base, get_db
from backend.main import app
from backend.models.schemas import AssistantQueryIn
from backend.seed import seed_all
from backend.services.explain import (
    answer_supply_chain_question,
    deserialize_explanation,
    explain_pair,
    explain_plan,
    explain_single_transfer,
    serialize_explanation,
)
from backend.services.explain import llm as llm_mod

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


def test_explain_plan_transfers_rejected_and_procurement():
    with _make_seeded_session() as db:
        plan_expl = explain_plan(db, dataset="demo", reference_date=ANCHOR)

        assert plan_expl.dataset == "demo"
        assert plan_expl.anchor_date == ANCHOR
        assert not plan_expl.llm_enhanced
        assert "demo" in plan_expl.executive_summary
        assert len(plan_expl.transfer_explanations) >= 3
        assert len(plan_expl.rejected_explanations) >= 1
        assert len(plan_expl.procurement_explanations) >= 1

        top = plan_expl.transfer_explanations[0]
        assert top.status == "proposed"
        assert top.from_facility_id == "fac-b"
        assert top.to_facility_id == "fac-a"
        assert top.medicine_id == "med-x"
        assert len(top.constraints_checked) == 4
        assert all(c.passed for c in top.constraints_checked)
        assert len(top.key_factors) >= 3
        assert top.counterfactual
        assert top.confidence_rationale

        # JSON roundtrip for TransferProposal.explanation_json
        encoded = serialize_explanation(top)
        decoded = deserialize_explanation(encoded)
        assert decoded is not None
        assert decoded.decision_index == top.decision_index
        assert decoded.headline == top.headline

        # Single transfer lookup works for both proposed and rejected decisions
        single_prop = explain_single_transfer(
            db, top.decision_index, dataset="demo", reference_date=ANCHOR
        )
        assert single_prop is not None
        assert single_prop.decision_index == top.decision_index

        first_rej = plan_expl.rejected_explanations[0]
        single_rej = explain_single_transfer(
            db, first_rej.decision_index, dataset="demo", reference_date=ANCHOR
        )
        assert single_rej is not None
        assert single_rej.status == "rejected"
        assert any(not c.passed for c in single_rej.constraints_checked)


def test_explain_pair_combines_stockout_expiry_and_actions():
    with _make_seeded_session() as db:
        pair = explain_pair(db, "fac-a", "med-x", dataset="demo", reference_date=ANCHOR)
        assert pair is not None
        assert pair.facility_code == "A"
        assert pair.medicine_code == "X"
        assert pair.severity == "critical"
        assert pair.risk_score >= 65.0
        assert len(pair.inbound_transfers) >= 1
        assert pair.procurement is not None
        assert len(pair.recommended_actions) >= 1

        donor_pair = explain_pair(db, "fac-b", "med-x", dataset="demo", reference_date=ANCHOR)
        assert donor_pair is not None
        assert donor_pair.estimated_units_wasted > 0
        assert len(donor_pair.outbound_transfers) >= 1

        missing = explain_pair(db, "fac-nope", "med-x", dataset="demo", reference_date=ANCHOR)
        assert missing is None


def test_assistant_answers_intents_and_entities():
    with _make_seeded_session() as db:
        stockout_resp = answer_supply_chain_question(
            db,
            AssistantQueryIn(
                question="What will stock out soon?",
                dataset="demo",
                reference_date=ANCHOR,
                use_llm=False,
            ),
        )
        assert stockout_resp.intent == "stockouts"
        assert "Facility A" in stockout_resp.answer
        assert stockout_resp.citations

        expiry_resp = answer_supply_chain_question(
            db,
            AssistantQueryIn(
                question="Which batches are at risk of expiring?",
                dataset="demo",
                reference_date=ANCHOR,
                use_llm=False,
            ),
        )
        assert expiry_resp.intent == "expiry"
        assert "51" in expiry_resp.answer or "wasted" in expiry_resp.answer
        assert any(c.kind == "expiry" for c in expiry_resp.citations)

        rejected_resp = answer_supply_chain_question(
            db,
            AssistantQueryIn(
                question="Which transfers were rejected and why?",
                dataset="demo",
                reference_date=ANCHOR,
                use_llm=False,
            ),
        )
        assert rejected_resp.intent == "rejected"
        assert rejected_resp.citations

        proc_resp = answer_supply_chain_question(
            db,
            AssistantQueryIn(
                question="What should we order from suppliers?",
                dataset="demo",
                reference_date=ANCHOR,
                use_llm=False,
            ),
        )
        assert proc_resp.intent == "procurement"
        assert any(c.kind == "procurement" for c in proc_resp.citations)

        pair_resp = answer_supply_chain_question(
            db,
            AssistantQueryIn(
                question="How is Facility A doing on Medicine X?",
                dataset="demo",
                reference_date=ANCHOR,
                use_llm=False,
            ),
        )
        assert pair_resp.intent == "pair_detail"
        assert "Facility A" in pair_resp.answer
        assert "Medicine X" in pair_resp.answer


def test_assistant_optional_llm_polish_and_fallback(monkeypatch):
    with _make_seeded_session() as db:
        monkeypatch.setattr(settings, "gemini_api_key", "fake-key")
        monkeypatch.setattr(llm_mod, "polish_narrative", lambda *_args, **_kwargs: "Polished grounded reply.")
        # assistant imports polish_narrative directly; patch both module bindings cleanly
        from backend.services.explain import assistant as assistant_mod

        monkeypatch.setattr(assistant_mod, "polish_narrative", lambda *_args, **_kwargs: "Polished grounded reply.")

        resp = answer_supply_chain_question(
            db,
            AssistantQueryIn(
                question="Give me a summary",
                dataset="demo",
                reference_date=ANCHOR,
                use_llm=True,
            ),
        )
        assert resp.llm_enhanced is True
        assert resp.answer == "Polished grounded reply."

        # Fallback when LLM call returns None
        monkeypatch.setattr(assistant_mod, "polish_narrative", lambda *_args, **_kwargs: None)
        fallback = answer_supply_chain_question(
            db,
            AssistantQueryIn(
                question="Give me a summary",
                dataset="demo",
                reference_date=ANCHOR,
                use_llm=True,
            ),
        )
        assert fallback.llm_enhanced is False
        assert "MediSync summary" in fallback.answer


def test_explain_api_endpoints():
    db = _make_seeded_session()

    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    try:
        client = TestClient(app)

        plan_resp = client.get("/api/explain/plan", params={"dataset": "demo"})
        assert plan_resp.status_code == 200
        plan_body = plan_resp.json()
        assert plan_body["transfer_explanations"]
        first_idx = plan_body["transfer_explanations"][0]["decision_index"]

        transfer_resp = client.get(f"/api/explain/transfer/{first_idx}", params={"dataset": "demo"})
        assert transfer_resp.status_code == 200
        assert transfer_resp.json()["decision_index"] == first_idx

        missing_transfer = client.get("/api/explain/transfer/99999", params={"dataset": "demo"})
        assert missing_transfer.status_code == 404

        pair_resp = client.get("/api/explain/pair/fac-a/med-x", params={"dataset": "demo"})
        assert pair_resp.status_code == 200
        assert pair_resp.json()["severity"] == "critical"

        missing_pair = client.get("/api/explain/pair/fac-a/missing", params={"dataset": "demo"})
        assert missing_pair.status_code == 404

        ask_resp = client.post(
            "/api/explain/ask",
            json={"question": f"Why decision #{first_idx}?", "dataset": "demo", "use_llm": False},
        )
        assert ask_resp.status_code == 200
        ask_body = ask_resp.json()
        assert ask_body["intent"] == "decision_why"
        assert ask_body["citations"]
    finally:
        app.dependency_overrides.clear()
        db.close()
