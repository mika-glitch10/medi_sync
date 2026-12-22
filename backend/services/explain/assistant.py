"""Grounded supply-chain Q&A assistant over forecast, expiry, and optimizer state."""

from __future__ import annotations

import re

from sqlalchemy.orm import Session

from backend.models.entities import Facility, Medicine
from backend.models.schemas import (
    AssistantQueryIn,
    AssistantResponseOut,
    ExplanationCitationOut,
)
from backend.services.expiry import analyze_batches, summarize_expiry_and_risk
from backend.services.forecast import forecast_all_pairs
from backend.services.optimizer import build_optimizer_plan
from backend.services.explain.explainer import explain_pair, explain_transfer_decision
from backend.services.explain.llm import has_llm_configured, polish_narrative

_ASSISTANT_SYSTEM_PROMPT = (
    "You are MediSync AI Assistant for hospital pharmacists and supply-chain coordinators. "
    "Answer clearly and concisely using ONLY the supplied grounded inventory facts, numbers, "
    "dates, and citations. Never fabricate numbers or recommendations."
)


_GENERIC_TOKENS = {"medicine", "facility", "hospital", "clinic", "health", "center", "centre"}


def _entity_matches(
    question_lower: str,
    entity_id: str,
    code: str,
    name: str,
    prefix: str,
    *,
    include_first_word: bool = False,
) -> bool:
    name_lower = name.lower()
    candidates = {entity_id.lower(), name_lower}
    # Add outer name and parenthetical alias, e.g. "Medicine X (Amoxicillin 500mg)"
    base_name = re.sub(r"\s*\([^)]*\)", "", name_lower).strip()
    if base_name:
        candidates.add(base_name)
    for paren in re.findall(r"\(([^)]+)\)", name_lower):
        candidates.add(paren.strip())
        paren_first = paren.strip().split()[0]
        if len(paren_first) >= 4 and paren_first not in _GENERIC_TOKENS:
            candidates.add(paren_first)

    code_lower = code.lower()
    if len(code_lower) >= 2:
        candidates.add(code_lower)
    else:
        candidates.add(f"{prefix} {code_lower}")

    if include_first_word and base_name:
        first_word = base_name.split()[0]
        if len(first_word) >= 4 and first_word not in _GENERIC_TOKENS:
            candidates.add(first_word)

    return any(re.search(rf"\b{re.escape(token)}\b", question_lower) for token in candidates)


def _match_entities(
    question_lower: str,
    facilities: list[Facility],
    medicines: list[Medicine],
) -> tuple[list[Facility], list[Medicine]]:
    matched_facs = [
        fac
        for fac in facilities
        if _entity_matches(question_lower, fac.id, fac.code, fac.name, "facility")
    ]
    matched_meds = [
        med
        for med in medicines
        if _entity_matches(
            question_lower, med.id, med.code, med.name, "medicine", include_first_word=True
        )
    ]
    return matched_facs, matched_meds


def _detect_intent(question_lower: str) -> str:
    if re.search(r"(decision\s*#?\d+|#\d+)", question_lower):
        return "decision_why"
    if any(k in question_lower for k in ("reject", "blocked", "why not", "cannot transfer", "denied")):
        return "rejected"
    if any(k in question_lower for k in ("expir", "fefo", "waste", "wastage", "quarantine", "spoil")):
        return "expiry"
    if any(k in question_lower for k in ("procure", "order", "purchase", "buy", "supplier", "cost", "budget")):
        return "procurement"
    if any(k in question_lower for k in ("stockout", "stock out", "run out", "shortage", "critical", "urgent")):
        return "stockouts"
    if any(k in question_lower for k in ("transfer", "redistribut", "move", "send", "donor", "why")):
        return "transfers"
    return "summary"


def answer_supply_chain_question(
    db: Session,
    query: AssistantQueryIn,
) -> AssistantResponseOut:
    """Answer a natural-language supply chain question grounded in live analytics."""
    dataset = query.dataset
    question = query.question.strip()
    q_lower = question.lower()

    facilities = (
        db.query(Facility).filter(Facility.dataset == dataset).order_by(Facility.code).all()
    )
    medicines = (
        db.query(Medicine).filter(Medicine.dataset == dataset).order_by(Medicine.code).all()
    )
    matched_facs, matched_meds = _match_entities(q_lower, facilities, medicines)
    intent = _detect_intent(q_lower)

    # Direct single-pair lookup when one facility and one medicine are explicitly named
    if len(matched_facs) == 1 and len(matched_meds) == 1 and intent in ("summary", "stockouts"):
        pair_expl = explain_pair(
            db,
            matched_facs[0].id,
            matched_meds[0].id,
            dataset=dataset,
            demand_multiplier=query.demand_multiplier,
            reference_date=query.reference_date,
        )
        if pair_expl is not None:
            citations = [
                ExplanationCitationOut(
                    kind="pair_risk",
                    id=f"{pair_expl.facility_id}:{pair_expl.medicine_id}",
                    label=pair_expl.headline,
                    detail=pair_expl.summary,
                )
            ]
            answer = f"{pair_expl.summary} Recommended actions: " + "; ".join(
                pair_expl.recommended_actions[:3]
            )
            return _maybe_polish(
                query=query,
                intent="pair_detail",
                answer=answer,
                confidence="High",
                citations=citations,
                followups=[
                    f"Which transfers involve {pair_expl.medicine_name}?",
                    f"What batches of {pair_expl.medicine_name} are expiring soon?",
                ],
            )

    med_filter = matched_meds[0].id if len(matched_meds) == 1 else None
    fac_ids = {f.id for f in matched_facs}
    med_ids = {m.id for m in matched_meds}

    if intent == "decision_why":
        match = re.search(r"(?:decision\s*#?|#)(\d+)", q_lower)
        idx = int(match.group(1)) if match else 1
        plan = build_optimizer_plan(
            db=db,
            dataset=dataset,
            demand_multiplier=query.demand_multiplier,
            reference_date=query.reference_date,
        )
        target = next(
            (r for r in plan.proposals + plan.rejected if r.decision_index == idx),
            None,
        )
        if target is None:
            return AssistantResponseOut(
                dataset=dataset,
                question=question,
                intent=intent,
                answer=f"No transfer decision #{idx} was found in dataset '{dataset}'.",
                confidence="High",
                citations=[],
                suggested_followups=["What are the recommended transfers?", "Give me a network summary."],
                llm_enhanced=False,
            )
        expl = explain_transfer_decision(target)
        return _maybe_polish(
            query=query,
            intent=intent,
            answer=f"{expl.headline}. {expl.summary} {expl.counterfactual}",
            confidence=expl.confidence,
            citations=[
                ExplanationCitationOut(
                    kind="transfer" if target.status == "proposed" else "rejected",
                    id=f"decision-{target.decision_index}",
                    label=expl.headline,
                    detail=expl.summary,
                )
            ],
            followups=[
                "Which transfers were rejected and why?",
                "What procurement orders are still needed?",
            ],
        )

    if intent == "expiry":
        summary = summarize_expiry_and_risk(
            db=db,
            dataset=dataset,
            demand_multiplier=query.demand_multiplier,
            reference_date=query.reference_date,
        )
        batches = analyze_batches(
            db=db,
            dataset=dataset,
            medicine_id=med_filter,
            at_risk_only=True,
            demand_multiplier=query.demand_multiplier,
            reference_date=query.reference_date,
        )
        if fac_ids:
            batches = [b for b in batches if b.facility_id in fac_ids]
        if med_ids:
            batches = [b for b in batches if b.medicine_id in med_ids]

        top_batches = batches[:4]
        citations = [
            ExplanationCitationOut(
                kind="expiry",
                id=b.batch_id,
                label=f"{b.batch_number} ({b.facility_code} / {b.medicine_code})",
                detail=f"{b.estimated_units_wasted} {b.medicine_unit} wasted, expires in {b.days_until_expiry}d -> {b.recommended_action}",
            )
            for b in top_batches
        ]
        if not top_batches:
            answer = f"No at-risk or expiring batches match your filter in '{dataset}'."
        else:
            lines = [
                f"{b.facility_name} ({b.medicine_name}, batch {b.batch_number}): "
                f"{b.estimated_units_wasted} {b.medicine_unit} projected wasted in "
                f"{b.days_until_expiry}d (${b.estimated_value_at_risk:,.2f}, action: {b.recommended_action})"
                for b in top_batches
            ]
            answer = (
                f"Expiry overview for '{dataset}': {summary.wasted_batches} batch(es) with projected "
                f"wastage totaling {summary.total_units_at_risk} units (${summary.total_value_at_risk:,.2f} "
                f"at risk). Top risks: " + "; ".join(lines) + "."
            )
        return _maybe_polish(
            query=query,
            intent=intent,
            answer=answer,
            confidence="High",
            citations=citations,
            followups=[
                "Which transfers rescue expiring stock?",
                "What medicines will stock out soon?",
            ],
        )

    if intent == "stockouts":
        forecasts = forecast_all_pairs(
            db=db,
            dataset=dataset,
            medicine_id=med_filter,
            demand_multiplier=query.demand_multiplier,
            reference_date=query.reference_date,
            include_series=False,
        )
        if fac_ids:
            forecasts = [f for f in forecasts if f.facility_id in fac_ids]
        if med_ids:
            forecasts = [f for f in forecasts if f.medicine_id in med_ids]
        urgent = [
            f
            for f in forecasts
            if f.days_to_stockout is not None and f.days_to_stockout <= 14.0
        ]
        urgent.sort(key=lambda f: f.days_to_stockout or 999.0)
        top = urgent[:5]
        citations = [
            ExplanationCitationOut(
                kind="forecast",
                id=f"{f.facility_id}:{f.medicine_id}",
                label=f"{f.facility_code} / {f.medicine_code}",
                detail=f"{f.current_stock} {f.medicine_unit}, {f.days_to_stockout:.1f}d to stockout ({f.stock_status})",
            )
            for f in top
        ]
        if not top:
            answer = f"No facility-medicine pairs are forecast to stock out within 14 days in '{dataset}'."
        else:
            items = [
                f"{f.facility_name} ({f.medicine_name}): {f.current_stock} {f.medicine_unit} left, "
                f"stockout in {f.days_to_stockout:.1f}d ({f.predicted_stockout_date.isoformat() if f.predicted_stockout_date else 'n/a'})"
                for f in top
            ]
            answer = (
                f"{len(urgent)} facility-medicine pair(s) face stockout within 14 days in '{dataset}'. "
                f"Most urgent: " + "; ".join(items) + "."
            )
        return _maybe_polish(
            query=query,
            intent=intent,
            answer=answer,
            confidence=top[0].confidence if top else "High",
            citations=citations,
            followups=[
                "What transfers cover these stockouts?",
                "What do we need to order from suppliers?",
            ],
        )

    plan = build_optimizer_plan(
        db=db,
        dataset=dataset,
        medicine_id=med_filter,
        demand_multiplier=query.demand_multiplier,
        reference_date=query.reference_date,
    )

    if intent == "rejected":
        rej_list = plan.rejected
        if fac_ids:
            rej_list = [
                r
                for r in rej_list
                if r.from_facility_id in fac_ids or r.to_facility_id in fac_ids
            ]
        top = rej_list[:4]
        citations = [
            ExplanationCitationOut(
                kind="rejected",
                id=f"decision-{r.decision_index}",
                label=f"{r.from_facility_code}->{r.to_facility_code} {r.medicine_code} ({r.reason_code})",
                detail=r.reason,
            )
            for r in top
        ]
        if not top:
            answer = f"No transfer candidates were rejected in '{dataset}' for the selected filter."
        else:
            answer = (
                f"{len(rej_list)} transfer candidate(s) were blocked by hard safety/transit/expiry constraints: "
                + " ".join(r.reason for r in top)
            )
        return _maybe_polish(
            query=query,
            intent=intent,
            answer=answer,
            confidence="High",
            citations=citations,
            followups=[
                "Which transfers were approved instead?",
                "What procurement orders cover the remaining shortfall?",
            ],
        )

    if intent == "procurement":
        procs = plan.procurement
        if fac_ids:
            procs = [p for p in procs if p.facility_id in fac_ids]
        top = procs[:5]
        total_cost = round(sum(p.estimated_cost for p in procs), 2)
        citations = [
            ExplanationCitationOut(
                kind="procurement",
                id=f"{p.facility_id}:{p.medicine_id}",
                label=f"{p.facility_code} / {p.medicine_code} ({p.urgency})",
                detail=f"Order {p.recommended_order_qty} {p.medicine_unit} by {p.order_by_date.isoformat()} (${p.estimated_cost:,.2f})",
            )
            for p in top
        ]
        if not top:
            answer = f"No external supplier orders are needed in '{dataset}'."
        else:
            items = [
                f"{p.facility_name} ({p.medicine_name}): order {p.recommended_order_qty} {p.medicine_unit} "
                f"by {p.order_by_date.isoformat()} ({p.urgency}, ${p.estimated_cost:,.2f})"
                for p in top
            ]
            answer = (
                f"{len(procs)} procurement order(s) recommended in '{dataset}' (total ${total_cost:,.2f}): "
                + "; ".join(items)
                + "."
            )
        return _maybe_polish(
            query=query,
            intent=intent,
            answer=answer,
            confidence=top[0].confidence if top else "High",
            citations=citations,
            followups=[
                "Why can't transfers cover all shortages?",
                "Which items are at expiry risk?",
            ],
        )

    # Transfers or general summary
    props = plan.proposals
    if fac_ids:
        props = [
            p for p in props if p.from_facility_id in fac_ids or p.to_facility_id in fac_ids
        ]
    top_props = props[:4]
    citations = [
        ExplanationCitationOut(
            kind="transfer",
            id=f"decision-{p.decision_index}",
            label=f"#{p.rank} {p.from_facility_code}->{p.to_facility_code} {p.medicine_code}",
            detail=p.reason,
        )
        for p in top_props
    ]

    if intent == "transfers":
        if not top_props:
            answer = f"No feasible inter-facility transfers were found in '{dataset}'."
        else:
            items = [
                f"#{p.rank}: {p.quantity} {p.medicine_unit} of {p.medicine_name} from "
                f"{p.from_facility_name} to {p.to_facility_name} (batch {p.batch_number}, "
                f"{p.transit_days:.2f}d transit)"
                for p in top_props
            ]
            answer = f"Recommended transfers ({len(props)} total): " + "; ".join(items) + "."
    else:
        exp_summary = summarize_expiry_and_risk(
            db=db,
            dataset=dataset,
            demand_multiplier=query.demand_multiplier,
            reference_date=query.reference_date,
        )
        top_risk = exp_summary.pair_risk_scores[0] if exp_summary.pair_risk_scores else None
        total_cost = round(sum(p.estimated_cost for p in plan.procurement), 2)
        risk_note = (
            f" Highest risk pair: {top_risk.facility_name} / {top_risk.medicine_name} "
            f"({top_risk.risk_score:.1f}/100, {top_risk.severity})."
            if top_risk
            else ""
        )
        answer = (
            f"MediSync summary for '{dataset}': {plan.proposal_count} recommended transfer(s), "
            f"{plan.rejected_count} blocked candidate(s), {plan.procurement_count} supplier order(s) "
            f"(${total_cost:,.2f}), and {exp_summary.total_units_at_risk} units at expiry risk "
            f"(${exp_summary.total_value_at_risk:,.2f}).{risk_note}"
        )
        if top_risk:
            citations.append(
                ExplanationCitationOut(
                    kind="pair_risk",
                    id=f"{top_risk.facility_id}:{top_risk.medicine_id}",
                    label=f"{top_risk.facility_code} / {top_risk.medicine_code} ({top_risk.severity})",
                    detail=f"Risk score {top_risk.risk_score:.1f}/100",
                )
            )

    return _maybe_polish(
        query=query,
        intent=intent,
        answer=answer,
        confidence=top_props[0].confidence if top_props else "High",
        citations=citations,
        followups=[
            "Which transfers were rejected and why?",
            "What batches are at risk of expiring?",
            "What should we order from suppliers?",
        ],
    )


def _maybe_polish(
    *,
    query: AssistantQueryIn,
    intent: str,
    answer: str,
    confidence: str,
    citations: list[ExplanationCitationOut],
    followups: list[str],
) -> AssistantResponseOut:
    llm_enhanced = False
    if query.use_llm and has_llm_configured():
        history_block = "\n".join(
            f"{msg.role}: {msg.content}" for msg in query.history[-4:]
        )
        citation_block = "\n".join(f"- [{c.kind}] {c.label}: {c.detail}" for c in citations)
        prompt = (
            f"User question: {query.question}\n"
            f"Recent history:\n{history_block or 'none'}\n\n"
            f"Grounded answer draft:\n{answer}\n\n"
            f"Citations:\n{citation_block or 'none'}\n\n"
            "Refine into a crisp, helpful response preserving all numbers and facts."
        )
        polished = polish_narrative(_ASSISTANT_SYSTEM_PROMPT, prompt)
        if polished:
            answer = polished
            llm_enhanced = True

    return AssistantResponseOut(
        dataset=query.dataset,
        question=query.question,
        intent=intent,
        answer=answer,
        confidence=confidence,
        citations=citations,
        suggested_followups=followups,
        llm_enhanced=llm_enhanced,
    )
