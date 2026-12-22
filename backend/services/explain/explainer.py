"""Deterministic, grounded decision explainability for MediSync AI."""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from sqlalchemy.orm import Session

from backend.models.schemas import (
    AlternativeSummaryOut,
    BatchExpiryOut,
    ConstraintCheckOut,
    ExplanationFactorOut,
    PairExplanationOut,
    PlanExplanationOut,
    ProcurementExplanationOut,
    ProcurementRecommendationOut,
    TransferExplanationOut,
    TransferRecommendationOut,
)
from backend.services.expiry import analyze_batches, compute_pair_risk_score
from backend.services.forecast import forecast_facility_medicine
from backend.services.optimizer import build_optimizer_plan
from backend.services.optimizer.constraints import SAFETY_STOCK_DAYS, ReasonCode
from backend.services.explain.llm import has_llm_configured, polish_narrative

_GROUNDING_SYSTEM_PROMPT = (
    "You are MediSync AI's supply-chain explainer. Summarize the provided facts concisely "
    "in plain clinical-logistics language. Do not invent, round away, or alter any facility, "
    "medicine, date, or quantity."
)


def _confidence_rationale(confidence: str, context: str) -> str:
    if confidence == "High":
        return f"High confidence: {context} is backed by stable consumption history and aligned forecast bounds."
    if confidence == "Medium":
        return f"Medium confidence: {context} shows moderate demand variability; monitor daily burn rate."
    return f"Low confidence: {context} relies on a volatile or sparse demand signal; review manually before dispatch."


def _build_constraints_checked(rec: TransferRecommendationOut) -> list[ConstraintCheckOut]:
    donor_surplus_ok = rec.respects_safety_stock
    donor_detail = (
        f"Donor retains {rec.donor_stock_after} {rec.medicine_unit} "
        f"(safety floor: {rec.donor_safety_stock} {rec.medicine_unit})."
        if donor_surplus_ok
        else f"Donor has {rec.donor_stock_before} {rec.medicine_unit} vs safety floor "
        f"{rec.donor_safety_stock} {rec.medicine_unit} and cannot spare stock."
    )

    transit_label = f"{rec.transit_days:.2f}d" if rec.transit_days is not None else "no route"
    stockout_label = (
        f"{rec.recipient_days_to_stockout:.1f}d"
        if rec.recipient_days_to_stockout is not None
        else "unknown"
    )
    arrives_stockout_detail = (
        f"Transit ({transit_label}) finishes before recipient stockout ({stockout_label})."
        if rec.arrives_before_stockout
        else f"Route ({transit_label}) does not arrive before stockout ({stockout_label})."
    )

    expiry_label = f"{rec.days_until_expiry}d" if rec.days_until_expiry is not None else "n/a"
    arrives_expiry_detail = (
        f"Batch shelf life ({expiry_label}) exceeds transit ({transit_label})."
        if rec.arrives_before_expiry
        else f"Batch shelf life ({expiry_label}) is insufficient for transit ({transit_label})."
    )

    capacity_detail = (
        f"{rec.to_facility_name} has capacity to store {rec.quantity} {rec.medicine_unit}."
        if rec.respects_capacity
        else f"{rec.to_facility_name} lacks free storage capacity for {rec.quantity} {rec.medicine_unit}."
    )

    return [
        ConstraintCheckOut(
            constraint="donor_safety_stock",
            passed=donor_surplus_ok,
            detail=donor_detail,
        ),
        ConstraintCheckOut(
            constraint="arrives_before_stockout",
            passed=rec.arrives_before_stockout,
            detail=arrives_stockout_detail,
        ),
        ConstraintCheckOut(
            constraint="arrives_before_expiry",
            passed=rec.arrives_before_expiry,
            detail=arrives_expiry_detail,
        ),
        ConstraintCheckOut(
            constraint="recipient_capacity",
            passed=rec.respects_capacity,
            detail=capacity_detail,
        ),
    ]


def explain_transfer_decision(
    rec: TransferRecommendationOut,
    *,
    rejected_for_same_need: list[TransferRecommendationOut] | None = None,
) -> TransferExplanationOut:
    """Build a structured, grounded explanation for a proposed or rejected transfer."""
    alternatives = [
        AlternativeSummaryOut(
            from_facility_id=alt.from_facility_id,
            from_facility_code=alt.from_facility_code,
            from_facility_name=alt.from_facility_name,
            reason_code=alt.reason_code,
            reason=alt.reason,
        )
        for alt in (rejected_for_same_need or [])
        if alt.from_facility_id != rec.from_facility_id or alt.reason_code != rec.reason_code
    ]

    constraints = _build_constraints_checked(rec)
    transit_text = f"{rec.transit_days:.2f}d" if rec.transit_days is not None else "no route"
    stockout_days_text = (
        f"{rec.recipient_days_to_stockout:.1f}d"
        if rec.recipient_days_to_stockout is not None
        else "n/a"
    )
    expiry_days_text = f"{rec.days_until_expiry}d" if rec.days_until_expiry is not None else "n/a"

    if rec.status == "proposed":
        headline = (
            f"Transfer {rec.quantity} {rec.medicine_unit} of {rec.medicine_name}: "
            f"{rec.from_facility_code} -> {rec.to_facility_code}"
        )
        lot_part = (
            f" using FEFO batch {rec.batch_number} (expires in {rec.days_until_expiry}d)"
            if rec.batch_number and rec.days_until_expiry is not None
            else ""
        )
        arrival_part = (
            f" arriving {rec.estimated_arrival_date.isoformat()} ({transit_text})"
            if rec.estimated_arrival_date is not None
            else ""
        )
        summary = (
            f"Send {rec.quantity} {rec.medicine_unit} of {rec.medicine_name} from "
            f"{rec.from_facility_name} to {rec.to_facility_name}{lot_part}{arrival_part}. "
            f"{rec.to_facility_name} reaches {rec.recipient_stock_after} {rec.medicine_unit} "
            f"(safety target {rec.recipient_safety_stock}), while {rec.from_facility_name} retains "
            f"{rec.donor_stock_after} {rec.medicine_unit} above its {rec.donor_safety_stock}-unit floor."
        )
        factors = [
            ExplanationFactorOut(
                label="Recipient stockout risk",
                value=f"{rec.recipient_stock_before} {rec.medicine_unit} ({stockout_days_text})",
                status="warning",
                detail=f"{rec.to_facility_name} is below its {rec.recipient_safety_stock}-unit safety stock.",
            ),
            ExplanationFactorOut(
                label="Donor transferable surplus",
                value=f"{rec.donor_stock_before} -> {rec.donor_stock_after} {rec.medicine_unit}",
                status="positive",
                detail=f"Stays above {rec.from_facility_name}'s {SAFETY_STOCK_DAYS}-day floor ({rec.donor_safety_stock} {rec.medicine_unit}).",
            ),
            ExplanationFactorOut(
                label="FEFO expiry & transit",
                value=f"{expiry_days_text} shelf life / {transit_text} transit",
                status="positive",
                detail="Prioritizes soonest-expiring eligible stock and arrives before stockout and expiry.",
            ),
        ]
        if rec.recipient_stockout_date is not None:
            counterfactual = (
                f"Without this transfer, {rec.to_facility_name} is projected to stock out on "
                f"{rec.recipient_stockout_date.isoformat()}, while {rec.from_facility_name} "
                f"holds excess stock expiring in {expiry_days_text}."
            )
        else:
            counterfactual = (
                f"Without this transfer, {rec.to_facility_name} remains under its "
                f"{rec.recipient_safety_stock}-unit safety buffer."
            )
    else:
        headline = (
            f"Blocked transfer of {rec.medicine_name}: "
            f"{rec.from_facility_code} -> {rec.to_facility_code} ({rec.reason_code})"
        )
        summary = rec.reason
        failed_labels = [c.constraint for c in constraints if not c.passed]
        factors = [
            ExplanationFactorOut(
                label="Blocking constraint",
                value=rec.reason_code,
                status="blocking",
                detail=rec.reason,
            ),
            ExplanationFactorOut(
                label="Donor position",
                value=f"{rec.donor_stock_before} / {rec.donor_safety_stock} {rec.medicine_unit}",
                status="info" if rec.respects_safety_stock else "blocking",
                detail="Current donor stock vs 14-day safety floor.",
            ),
            ExplanationFactorOut(
                label="Logistics window",
                value=f"transit {transit_text}, expiry {expiry_days_text}, stockout {stockout_days_text}",
                status="info" if not failed_labels else "warning",
                detail=f"Failed checks: {', '.join(failed_labels) if failed_labels else rec.reason_code}.",
            ),
        ]
        counterfactual = (
            f"Approving this transfer would violate {rec.reason_code}, putting patient "
            f"supply safety or batch viability at risk."
        )

    return TransferExplanationOut(
        dataset=rec.dataset,
        decision_index=rec.decision_index,
        rank=rec.rank,
        status=rec.status,
        reason_code=rec.reason_code,
        headline=headline,
        summary=summary,
        from_facility_id=rec.from_facility_id,
        from_facility_name=rec.from_facility_name,
        to_facility_id=rec.to_facility_id,
        to_facility_name=rec.to_facility_name,
        medicine_id=rec.medicine_id,
        medicine_name=rec.medicine_name,
        medicine_unit=rec.medicine_unit,
        batch_id=rec.batch_id,
        batch_number=rec.batch_number,
        quantity=rec.quantity,
        confidence=rec.confidence,
        confidence_rationale=_confidence_rationale(
            rec.confidence,
            f"{rec.medicine_name} demand between {rec.from_facility_code} and {rec.to_facility_code}",
        ),
        counterfactual=counterfactual,
        key_factors=factors,
        constraints_checked=constraints,
        alternatives_considered=alternatives,
    )


def explain_procurement_decision(
    proc: ProcurementRecommendationOut,
) -> ProcurementExplanationOut:
    """Build a structured explanation for a supplier procurement recommendation."""
    headline = (
        f"Order {proc.recommended_order_qty} {proc.medicine_unit} of {proc.medicine_name} "
        f"for {proc.facility_code} ({proc.urgency})"
    )
    cover_text = (
        f"{proc.days_of_cover_after_transfers:.1f}d"
        if proc.days_of_cover_after_transfers is not None
        else "n/a"
    )
    factors = [
        ExplanationFactorOut(
            label="Post-transfer stock",
            value=f"{proc.stock_after_transfers} {proc.medicine_unit} ({cover_text} cover)",
            status="warning" if proc.uncovered_gap_units > 0 else "info",
            detail=(
                f"Includes +{proc.inbound_transfer_qty} inbound and -{proc.outbound_transfer_qty} "
                f"outbound transfers; safety stock is {proc.safety_stock_units} {proc.medicine_unit}."
            ),
        ),
        ExplanationFactorOut(
            label="Supplier lead time & demand",
            value=f"{proc.supplier_lead_time_days}d @ {proc.forecast_daily_demand:.2f}/day",
            status="info",
            detail="Order quantity covers forecast consumption during supplier lead time plus safety buffer.",
        ),
        ExplanationFactorOut(
            label="Order timing & cost",
            value=f"By {proc.order_by_date.isoformat()} (${proc.estimated_cost:,.2f})",
            status="warning" if proc.urgency == "immediate" else "positive",
            detail=f"Urgency classified as {proc.urgency} ({proc.reason_code}).",
        ),
    ]
    counterfactual = (
        f"Delaying this {proc.recommended_order_qty}-{proc.medicine_unit} order past "
        f"{proc.order_by_date.isoformat()} risks a {proc.supplier_lead_time_days}-day supply "
        f"gap at {proc.facility_name}."
    )
    return ProcurementExplanationOut(
        dataset=proc.dataset,
        facility_id=proc.facility_id,
        facility_name=proc.facility_name,
        medicine_id=proc.medicine_id,
        medicine_name=proc.medicine_name,
        medicine_unit=proc.medicine_unit,
        urgency=proc.urgency,
        reason_code=proc.reason_code,
        headline=headline,
        summary=proc.reason,
        recommended_order_qty=proc.recommended_order_qty,
        order_by_date=proc.order_by_date,
        estimated_cost=proc.estimated_cost,
        confidence=proc.confidence,
        confidence_rationale=_confidence_rationale(
            proc.confidence, f"{proc.facility_code} {proc.medicine_name} replenishment forecast"
        ),
        counterfactual=counterfactual,
        key_factors=factors,
    )


def explain_plan(
    db: Session,
    *,
    dataset: str = "demo",
    medicine_id: str | None = None,
    demand_multiplier: float = 1.0,
    reference_date: date | None = None,
    use_llm: bool = False,
) -> PlanExplanationOut:
    """Explain the full redistribution and procurement plan for a dataset."""
    plan = build_optimizer_plan(
        db=db,
        dataset=dataset,
        medicine_id=medicine_id,
        demand_multiplier=demand_multiplier,
        reference_date=reference_date,
    )
    rejected_by_need: dict[tuple[str, str], list[TransferRecommendationOut]] = defaultdict(list)
    for rej in plan.rejected:
        rejected_by_need[(rej.to_facility_id, rej.medicine_id)].append(rej)

    transfer_expls = [
        explain_transfer_decision(
            prop,
            rejected_for_same_need=rejected_by_need.get((prop.to_facility_id, prop.medicine_id)),
        )
        for prop in plan.proposals
    ]
    rejected_expls = [explain_transfer_decision(rej) for rej in plan.rejected]
    proc_expls = [explain_procurement_decision(proc) for proc in plan.procurement]

    total_units = sum(p.quantity for p in plan.proposals)
    total_cost = round(sum(p.estimated_cost for p in plan.procurement), 2)
    immediate_orders = sum(1 for p in plan.procurement if p.urgency == "immediate")

    parts = [
        f"Plan for '{dataset}' (anchor {plan.anchor_date.isoformat()}): "
        f"{plan.proposal_count} feasible transfer(s) moving {total_units} units, "
        f"{plan.rejected_count} blocked candidate(s), and {plan.procurement_count} supplier "
        f"order(s) totaling ${total_cost:,.2f}."
    ]
    if transfer_expls:
        parts.append(f"Top transfer priority: {transfer_expls[0].headline}.")
    if immediate_orders:
        parts.append(f"{immediate_orders} procurement line(s) require immediate ordering.")
    executive_summary = " ".join(parts)

    llm_enhanced = False
    if use_llm and has_llm_configured():
        polished = polish_narrative(
            _GROUNDING_SYSTEM_PROMPT,
            f"Summarize this supply plan in 2-3 crisp sentences:\n{executive_summary}",
        )
        if polished:
            executive_summary = polished
            llm_enhanced = True

    return PlanExplanationOut(
        dataset=dataset,
        anchor_date=plan.anchor_date,
        executive_summary=executive_summary,
        transfer_explanations=transfer_expls,
        rejected_explanations=rejected_expls,
        procurement_explanations=proc_expls,
        llm_enhanced=llm_enhanced,
    )


def explain_single_transfer(
    db: Session,
    decision_index: int,
    *,
    dataset: str = "demo",
    medicine_id: str | None = None,
    demand_multiplier: float = 1.0,
    reference_date: date | None = None,
    use_llm: bool = False,
) -> TransferExplanationOut | None:
    """Return the explanation for a single optimizer transfer or rejected alternative."""
    plan_expl = explain_plan(
        db=db,
        dataset=dataset,
        medicine_id=medicine_id,
        demand_multiplier=demand_multiplier,
        reference_date=reference_date,
        use_llm=False,
    )
    for item in plan_expl.transfer_explanations + plan_expl.rejected_explanations:
        if item.decision_index == decision_index:
            if use_llm and has_llm_configured():
                polished = polish_narrative(
                    _GROUNDING_SYSTEM_PROMPT,
                    f"Clarify this decision in 2 concise sentences:\n{item.summary}\n{item.counterfactual}",
                )
                if polished:
                    return item.model_copy(update={"summary": polished, "llm_enhanced": True})
            return item
    return None


def explain_pair(
    db: Session,
    facility_id: str,
    medicine_id: str,
    *,
    dataset: str = "demo",
    demand_multiplier: float = 1.0,
    reference_date: date | None = None,
    use_llm: bool = False,
) -> PairExplanationOut | None:
    """Explain combined stockout, expiry, transfer, and procurement posture for one pair."""
    forecast = forecast_facility_medicine(
        db=db,
        dataset=dataset,
        facility_id=facility_id,
        medicine_id=medicine_id,
        demand_multiplier=demand_multiplier,
        reference_date=reference_date,
    )
    if forecast is None:
        return None

    batches: list[BatchExpiryOut] = analyze_batches(
        db=db,
        dataset=dataset,
        facility_id=facility_id,
        medicine_id=medicine_id,
        demand_multiplier=demand_multiplier,
        reference_date=reference_date,
        forecasts=[forecast],
    )
    wasted_units = sum(b.estimated_units_wasted for b in batches)
    value_at_risk = round(sum(b.estimated_value_at_risk for b in batches), 2)
    risk_score, severity = compute_pair_risk_score(
        days_to_stockout=forecast.days_to_stockout,
        criticality=forecast.criticality,
        estimated_units_wasted=wasted_units,
        current_stock=forecast.current_stock,
    )

    plan_expl = explain_plan(
        db=db,
        dataset=dataset,
        medicine_id=medicine_id,
        demand_multiplier=demand_multiplier,
        reference_date=reference_date,
        use_llm=False,
    )
    inbound = [
        t for t in plan_expl.transfer_explanations if t.to_facility_id == facility_id
    ]
    outbound = [
        t for t in plan_expl.transfer_explanations if t.from_facility_id == facility_id
    ]
    procurement = next(
        (p for p in plan_expl.procurement_explanations if p.facility_id == facility_id),
        None,
    )

    days_text = (
        f"{forecast.days_to_stockout:.1f}d" if forecast.days_to_stockout is not None else "n/a"
    )
    headline = (
        f"{forecast.facility_name} / {forecast.medicine_name}: "
        f"{severity.upper()} risk ({risk_score:.1f}/100)"
    )

    actions: list[str] = []
    for t in inbound:
        actions.append(t.headline)
    for t in outbound:
        actions.append(t.headline)
    if procurement:
        actions.append(procurement.headline)
    for b in batches:
        if b.recommended_action != "monitor":
            actions.append(f"Batch {b.batch_number}: {b.recommendation_detail}")
    if not actions:
        actions.append("Continue standard FEFO dispensing and routine monitoring.")

    summary_parts = [
        f"{forecast.facility_name} holds {forecast.current_stock} {forecast.medicine_unit} of "
        f"{forecast.medicine_name} against {forecast.forecast_daily_demand:.2f}/day forecast "
        f"demand (days to stockout: {days_text}, status: {forecast.stock_status})."
    ]
    if wasted_units > 0:
        summary_parts.append(
            f"FEFO projection flags {wasted_units} {forecast.medicine_unit} at expiry risk "
            f"(${value_at_risk:,.2f} value at risk)."
        )
    if inbound or outbound or procurement:
        summary_parts.append(
            f"Optimizer recommends {len(inbound)} inbound transfer(s), {len(outbound)} outbound "
            f"transfer(s), and {'an external order' if procurement else 'no external order'}."
        )
    summary = " ".join(summary_parts)

    factors = [
        ExplanationFactorOut(
            label="Stockout horizon",
            value=f"{days_text} ({forecast.stock_status})",
            status="warning" if forecast.stock_status in ("critical", "low") else "positive",
            detail=f"Safety stock floor is {forecast.safety_stock_units} {forecast.medicine_unit}; model={forecast.model_used}.",
        ),
        ExplanationFactorOut(
            label="Expiry waste exposure",
            value=f"{wasted_units} {forecast.medicine_unit} (${value_at_risk:,.2f})",
            status="warning" if wasted_units > 0 else "positive",
            detail=f"Evaluated across {len(batches)} active batch(es) in FEFO order.",
        ),
        ExplanationFactorOut(
            label="Composite risk score",
            value=f"{risk_score:.1f}/100 ({severity})",
            status="warning" if severity in ("critical", "high") else "info",
            detail=f"Combines stockout urgency, expiry exposure, and {forecast.criticality} criticality.",
        ),
    ]

    llm_enhanced = False
    if use_llm and has_llm_configured():
        polished = polish_narrative(
            _GROUNDING_SYSTEM_PROMPT,
            f"Summarize this facility-medicine status in 2-3 sentences:\n{summary}",
        )
        if polished:
            summary = polished
            llm_enhanced = True

    return PairExplanationOut(
        dataset=dataset,
        facility_id=forecast.facility_id,
        facility_code=forecast.facility_code,
        facility_name=forecast.facility_name,
        medicine_id=forecast.medicine_id,
        medicine_code=forecast.medicine_code,
        medicine_name=forecast.medicine_name,
        medicine_unit=forecast.medicine_unit,
        criticality=forecast.criticality,
        current_stock=forecast.current_stock,
        forecast_daily_demand=forecast.forecast_daily_demand,
        days_to_stockout=forecast.days_to_stockout,
        stock_status=forecast.stock_status,
        risk_score=risk_score,
        severity=severity,
        estimated_units_wasted=wasted_units,
        estimated_value_at_risk=value_at_risk,
        headline=headline,
        summary=summary,
        recommended_actions=actions,
        key_factors=factors,
        inbound_transfers=inbound,
        outbound_transfers=outbound,
        procurement=procurement,
        llm_enhanced=llm_enhanced,
    )


def serialize_explanation(explanation: TransferExplanationOut) -> str:
    """Serialize a transfer explanation for TransferProposal.explanation_json."""
    return explanation.model_dump_json()


def deserialize_explanation(raw: str | None) -> TransferExplanationOut | None:
    """Parse TransferProposal.explanation_json back into TransferExplanationOut."""
    if not raw:
        return None
    return TransferExplanationOut.model_validate_json(raw)
