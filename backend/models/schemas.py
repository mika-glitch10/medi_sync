from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field


class FacilityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    dataset: str
    code: str
    name: str
    type: str
    lat: float
    lng: float
    storage_capacity: int
    region: str


class MedicineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    dataset: str
    code: str
    name: str
    category: str
    criticality: str
    unit: str
    supplier_lead_time_days: int
    unit_price: float


class BatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    dataset: str
    facility_id: str
    medicine_id: str
    batch_number: str
    quantity: int
    expiry_date: date
    received_date: date


class DistanceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    from_facility_id: str
    to_facility_id: str
    distance_km: float
    transport_hours: float
    transport_days: float


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    dataset: str
    proposal_id: str | None
    action: str
    actor_role: str
    actor_name: str
    details: str
    previous_qty: int | None
    new_qty: int | None
    created_at: datetime


class TransferProposalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    dataset: str
    from_facility_id: str
    to_facility_id: str
    medicine_id: str
    batch_id: str | None
    quantity: int
    reason: str
    status: str
    confidence: str
    transit_days: float
    estimated_arrival_date: date | None
    recipient_stockout_date: date | None
    batch_expiry_date: date | None
    approved_by: str | None
    created_at: datetime
    updated_at: datetime
    explanation: "TransferExplanationOut | None" = None
    audit_logs: list[AuditLogOut] = []


class ProposalSyncIn(BaseModel):
    dataset: Literal["demo", "network"] = "demo"
    medicine_id: str | None = None
    demand_multiplier: float = Field(1.0, ge=0.25, le=3.0)
    reference_date: date | None = None
    actor_name: str = Field("Optimizer Engine", min_length=1, max_length=120)
    actor_role: Literal["Pharmacist", "Admin", "System"] = "System"


class ProposalActionIn(BaseModel):
    actor_name: str = Field(..., min_length=1, max_length=120)
    actor_role: Literal["Pharmacist", "Admin", "System"] = "Pharmacist"
    note: str | None = None


class ProposalEditQtyIn(BaseModel):
    quantity: int = Field(..., gt=0)
    actor_name: str = Field(..., min_length=1, max_length=120)
    actor_role: Literal["Pharmacist", "Admin", "System"] = "Pharmacist"
    note: str | None = None


class DatasetSummaryOut(BaseModel):
    dataset: str
    facilities: int
    medicines: int
    batches: int
    total_units: int
    consumption_logs: int
    distances: int


class ForecastPointOut(BaseModel):
    date: date
    actual: float | None = None
    predicted: float | None = None
    lower: float | None = None
    upper: float | None = None
    projected_stock: float | None = None


class StockoutForecastOut(BaseModel):
    dataset: str
    facility_id: str
    facility_code: str
    facility_name: str
    facility_type: str
    medicine_id: str
    medicine_code: str
    medicine_name: str
    medicine_unit: str
    criticality: str
    supplier_lead_time_days: int
    current_stock: int
    avg_daily_demand: float
    forecast_daily_demand: float
    days_to_stockout: float | None
    days_to_stockout_low: float | None
    days_to_stockout_high: float | None
    predicted_stockout_date: date | None
    safety_stock_units: int
    stock_status: str
    model_used: str
    confidence: str
    series: list[ForecastPointOut] = []


class BatchExpiryOut(BaseModel):
    dataset: str
    batch_id: str
    batch_number: str
    facility_id: str
    facility_code: str
    facility_name: str
    medicine_id: str
    medicine_code: str
    medicine_name: str
    medicine_unit: str
    criticality: str
    quantity: int
    received_date: date
    expiry_date: date
    days_until_expiry: int
    daily_demand_forecast: float
    projected_units_consumed: int
    estimated_units_wasted: int
    estimated_value_at_risk: float
    expiry_risk: str  # expired | critical | at_risk | safe
    recommended_action: str  # quarantine | discount_redistribute | transfer | prioritise_fefo | monitor
    recommendation_detail: str


class PairRiskScoreOut(BaseModel):
    dataset: str
    facility_id: str
    facility_code: str
    facility_name: str
    medicine_id: str
    medicine_code: str
    medicine_name: str
    criticality: str
    current_stock: int
    days_to_stockout: float | None
    stock_status: str
    estimated_units_wasted: int
    near_expiry_batches: int
    risk_score: float
    severity: str  # critical | high | medium | low


class ExpirySummaryOut(BaseModel):
    dataset: str
    total_batches: int
    at_risk_batches: int
    wasted_batches: int
    total_units_at_risk: int
    total_value_at_risk: float
    by_action: dict[str, int]
    pair_risk_scores: list[PairRiskScoreOut]


class TransferRecommendationOut(BaseModel):
    dataset: str
    rank: int
    decision_index: int
    status: str  # proposed | rejected
    reason_code: str
    from_facility_id: str
    from_facility_code: str
    from_facility_name: str
    to_facility_id: str
    to_facility_code: str
    to_facility_name: str
    medicine_id: str
    medicine_code: str
    medicine_name: str
    medicine_unit: str
    criticality: str
    batch_id: str | None = None
    batch_number: str | None = None
    quantity: int
    reason: str
    confidence: str
    transit_days: float | None = None
    distance_km: float | None = None
    estimated_arrival_date: date | None = None
    recipient_stockout_date: date | None = None
    recipient_days_to_stockout: float | None = None
    batch_expiry_date: date | None = None
    days_until_expiry: int | None = None
    donor_stock_before: int
    donor_stock_after: int
    donor_safety_stock: int
    recipient_stock_before: int
    recipient_stock_after: int
    recipient_safety_stock: int
    arrives_before_stockout: bool
    arrives_before_expiry: bool
    respects_safety_stock: bool
    respects_capacity: bool
    score: float


class ProcurementRecommendationOut(BaseModel):
    dataset: str
    facility_id: str
    facility_code: str
    facility_name: str
    medicine_id: str
    medicine_code: str
    medicine_name: str
    medicine_unit: str
    criticality: str
    current_stock: int
    inbound_transfer_qty: int
    outbound_transfer_qty: int
    stock_after_transfers: int
    forecast_daily_demand: float
    safety_stock_units: int
    supplier_lead_time_days: int
    days_of_cover_after_transfers: float | None
    uncovered_gap_units: int
    recommended_order_qty: int
    order_by_date: date
    urgency: str  # immediate | scheduled
    estimated_cost: float
    reason_code: str  # redistribution_shortfall | replenishment
    reason: str
    confidence: str


class OptimizerPlanOut(BaseModel):
    dataset: str
    anchor_date: date
    safety_stock_days: int
    proposal_count: int
    rejected_count: int
    procurement_count: int
    proposals: list[TransferRecommendationOut]
    rejected: list[TransferRecommendationOut]
    procurement: list[ProcurementRecommendationOut]


class ExplanationFactorOut(BaseModel):
    label: str
    value: str
    status: str  # positive | warning | blocking | info
    detail: str


class ConstraintCheckOut(BaseModel):
    constraint: str
    passed: bool
    detail: str


class AlternativeSummaryOut(BaseModel):
    from_facility_id: str
    from_facility_code: str
    from_facility_name: str
    reason_code: str
    reason: str


class TransferExplanationOut(BaseModel):
    dataset: str
    decision_index: int
    rank: int
    status: str  # proposed | rejected
    reason_code: str
    headline: str
    summary: str
    from_facility_id: str
    from_facility_name: str
    to_facility_id: str
    to_facility_name: str
    medicine_id: str
    medicine_name: str
    medicine_unit: str
    batch_id: str | None = None
    batch_number: str | None = None
    quantity: int
    confidence: str
    confidence_rationale: str
    counterfactual: str
    key_factors: list[ExplanationFactorOut] = []
    constraints_checked: list[ConstraintCheckOut] = []
    alternatives_considered: list[AlternativeSummaryOut] = []
    llm_enhanced: bool = False


class ProcurementExplanationOut(BaseModel):
    dataset: str
    facility_id: str
    facility_name: str
    medicine_id: str
    medicine_name: str
    medicine_unit: str
    urgency: str
    reason_code: str
    headline: str
    summary: str
    recommended_order_qty: int
    order_by_date: date
    estimated_cost: float
    confidence: str
    confidence_rationale: str
    counterfactual: str
    key_factors: list[ExplanationFactorOut] = []
    llm_enhanced: bool = False


class PlanExplanationOut(BaseModel):
    dataset: str
    anchor_date: date
    executive_summary: str
    transfer_explanations: list[TransferExplanationOut] = []
    rejected_explanations: list[TransferExplanationOut] = []
    procurement_explanations: list[ProcurementExplanationOut] = []
    llm_enhanced: bool = False


class PairExplanationOut(BaseModel):
    dataset: str
    facility_id: str
    facility_code: str
    facility_name: str
    medicine_id: str
    medicine_code: str
    medicine_name: str
    medicine_unit: str
    criticality: str
    current_stock: int
    forecast_daily_demand: float
    days_to_stockout: float | None
    stock_status: str
    risk_score: float
    severity: str
    estimated_units_wasted: int
    estimated_value_at_risk: float
    headline: str
    summary: str
    recommended_actions: list[str] = []
    key_factors: list[ExplanationFactorOut] = []
    inbound_transfers: list[TransferExplanationOut] = []
    outbound_transfers: list[TransferExplanationOut] = []
    procurement: ProcurementExplanationOut | None = None
    llm_enhanced: bool = False


class ExplanationCitationOut(BaseModel):
    kind: str  # forecast | expiry | transfer | rejected | procurement | pair_risk
    id: str
    label: str
    detail: str


class AssistantMessageIn(BaseModel):
    role: str
    content: str


class AssistantQueryIn(BaseModel):
    question: str = Field(..., min_length=1)
    dataset: Literal["demo", "network"] = "demo"
    demand_multiplier: float = Field(1.0, ge=0.25, le=3.0)
    reference_date: date | None = None
    use_llm: bool = True
    history: list[AssistantMessageIn] = []


class AssistantResponseOut(BaseModel):
    dataset: str
    question: str
    intent: str
    answer: str
    confidence: str
    citations: list[ExplanationCitationOut] = []
    suggested_followups: list[str] = []
    llm_enhanced: bool = False
