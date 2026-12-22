export type DatasetKey = "demo" | "network";
export type ActiveTab = "dashboard" | "medicine" | "recommendations" | "simulator";

export interface DatasetSummary {
  dataset: string;
  facilities: number;
  medicines: number;
  batches: number;
  total_units: number;
  consumption_logs: number;
  distances: number;
}

export interface Facility {
  id: string;
  dataset: string;
  code: string;
  name: string;
  type: string;
  lat: number;
  lng: number;
  storage_capacity: number;
  region: string;
}

export interface Medicine {
  id: string;
  dataset: string;
  code: string;
  name: string;
  category: string;
  criticality: string;
  unit: string;
  supplier_lead_time_days: number;
  unit_price: number;
}

export interface ForecastPoint {
  date: string;
  actual: number | null;
  predicted: number | null;
  lower: number | null;
  upper: number | null;
  projected_stock: number | null;
}

export interface StockoutForecast {
  dataset: string;
  facility_id: string;
  facility_code: string;
  facility_name: string;
  facility_type: string;
  medicine_id: string;
  medicine_code: string;
  medicine_name: string;
  medicine_unit: string;
  criticality: string;
  supplier_lead_time_days: number;
  current_stock: number;
  avg_daily_demand: number;
  forecast_daily_demand: number;
  days_to_stockout: number | null;
  days_to_stockout_low: number | null;
  days_to_stockout_high: number | null;
  predicted_stockout_date: string | null;
  safety_stock_units: number;
  stock_status: string;
  model_used: string;
  confidence: string;
  series: ForecastPoint[];
}

export interface BatchExpiry {
  dataset: string;
  batch_id: string;
  batch_number: string;
  facility_id: string;
  facility_code: string;
  facility_name: string;
  medicine_id: string;
  medicine_code: string;
  medicine_name: string;
  medicine_unit: string;
  criticality: string;
  quantity: number;
  received_date: string;
  expiry_date: string;
  days_until_expiry: number;
  daily_demand_forecast: number;
  projected_units_consumed: number;
  estimated_units_wasted: number;
  estimated_value_at_risk: number;
  expiry_risk: "expired" | "critical" | "at_risk" | "safe";
  recommended_action: string;
  recommendation_detail: string;
}

export interface PairRiskScore {
  dataset: string;
  facility_id: string;
  facility_code: string;
  facility_name: string;
  medicine_id: string;
  medicine_code: string;
  medicine_name: string;
  criticality: string;
  current_stock: number;
  days_to_stockout: number | null;
  stock_status: string;
  estimated_units_wasted: number;
  near_expiry_batches: number;
  risk_score: number;
  severity: "critical" | "high" | "medium" | "low";
}

export interface ExpirySummary {
  dataset: string;
  total_batches: number;
  at_risk_batches: number;
  wasted_batches: number;
  total_units_at_risk: number;
  total_value_at_risk: number;
  by_action: Record<string, number>;
  pair_risk_scores: PairRiskScore[];
}

export interface TransferRecommendation {
  dataset: string;
  rank: number;
  decision_index: number;
  status: "proposed" | "rejected";
  reason_code: string;
  from_facility_id: string;
  from_facility_code: string;
  from_facility_name: string;
  to_facility_id: string;
  to_facility_code: string;
  to_facility_name: string;
  medicine_id: string;
  medicine_code: string;
  medicine_name: string;
  medicine_unit: string;
  criticality: string;
  batch_id: string | null;
  batch_number: string | null;
  quantity: number;
  reason: string;
  confidence: string;
  transit_days: number | null;
  distance_km: number | null;
  estimated_arrival_date: string | null;
  recipient_stockout_date: string | null;
  recipient_days_to_stockout: number | null;
  batch_expiry_date: string | null;
  days_until_expiry: number | null;
  donor_stock_before: number;
  donor_stock_after: number;
  donor_safety_stock: number;
  recipient_stock_before: number;
  recipient_stock_after: number;
  recipient_safety_stock: number;
  arrives_before_stockout: boolean;
  arrives_before_expiry: boolean;
  respects_safety_stock: boolean;
  respects_capacity: boolean;
  score: number;
}

export interface ProcurementRecommendation {
  dataset: string;
  facility_id: string;
  facility_code: string;
  facility_name: string;
  medicine_id: string;
  medicine_code: string;
  medicine_name: string;
  medicine_unit: string;
  criticality: string;
  current_stock: number;
  inbound_transfer_qty: number;
  outbound_transfer_qty: number;
  stock_after_transfers: number;
  forecast_daily_demand: number;
  safety_stock_units: number;
  supplier_lead_time_days: number;
  days_of_cover_after_transfers: number | null;
  uncovered_gap_units: number;
  recommended_order_qty: number;
  order_by_date: string;
  urgency: "immediate" | "scheduled";
  estimated_cost: number;
  reason_code: string;
  reason: string;
  confidence: string;
}

export interface OptimizerPlan {
  dataset: string;
  anchor_date: string;
  safety_stock_days: number;
  proposal_count: number;
  rejected_count: number;
  procurement_count: number;
  proposals: TransferRecommendation[];
  rejected: TransferRecommendation[];
  procurement: ProcurementRecommendation[];
}

export interface ExplanationFactor {
  label: string;
  value: string;
  status: "positive" | "warning" | "blocking" | "info";
  detail: string;
}

export interface ConstraintCheck {
  constraint: string;
  passed: boolean;
  detail: string;
}

export interface AlternativeSummary {
  from_facility_id: string;
  from_facility_code: string;
  from_facility_name: string;
  reason_code: string;
  reason: string;
}

export interface TransferExplanation {
  dataset: string;
  decision_index: number;
  rank: number;
  status: "proposed" | "rejected";
  reason_code: string;
  headline: string;
  summary: string;
  from_facility_id: string;
  from_facility_name: string;
  to_facility_id: string;
  to_facility_name: string;
  medicine_id: string;
  medicine_name: string;
  medicine_unit: string;
  batch_id: string | null;
  batch_number: string | null;
  quantity: number;
  confidence: string;
  confidence_rationale: string;
  counterfactual: string;
  key_factors: ExplanationFactor[];
  constraints_checked: ConstraintCheck[];
  alternatives_considered: AlternativeSummary[];
  llm_enhanced: boolean;
}

export interface ProcurementExplanation {
  dataset: string;
  facility_id: string;
  facility_name: string;
  medicine_id: string;
  medicine_name: string;
  medicine_unit: string;
  urgency: string;
  reason_code: string;
  headline: string;
  summary: string;
  recommended_order_qty: number;
  order_by_date: string;
  estimated_cost: number;
  confidence: string;
  confidence_rationale: string;
  counterfactual: string;
  key_factors: ExplanationFactor[];
  llm_enhanced: boolean;
}

export interface PlanExplanation {
  dataset: string;
  anchor_date: string;
  executive_summary: string;
  transfer_explanations: TransferExplanation[];
  rejected_explanations: TransferExplanation[];
  procurement_explanations: ProcurementExplanation[];
  llm_enhanced: boolean;
}

export interface PairExplanation {
  dataset: string;
  facility_id: string;
  facility_code: string;
  facility_name: string;
  medicine_id: string;
  medicine_code: string;
  medicine_name: string;
  medicine_unit: string;
  criticality: string;
  current_stock: number;
  forecast_daily_demand: number;
  days_to_stockout: number | null;
  stock_status: string;
  risk_score: number;
  severity: string;
  estimated_units_wasted: number;
  estimated_value_at_risk: number;
  headline: string;
  summary: string;
  recommended_actions: string[];
  key_factors: ExplanationFactor[];
  inbound_transfers: TransferExplanation[];
  outbound_transfers: TransferExplanation[];
  procurement: ProcurementExplanation | null;
  llm_enhanced: boolean;
}

export type ProposalStatus = "pending" | "approved" | "rejected" | "executed";
export type ActorRole = "Pharmacist" | "Admin" | "System";
export type AuditAction = "proposed" | "approved" | "rejected" | "edited" | "executed";

export interface AuditLog {
  id: number;
  dataset: string;
  proposal_id: string | null;
  action: AuditAction | string;
  actor_role: ActorRole | string;
  actor_name: string;
  details: string;
  previous_qty: number | null;
  new_qty: number | null;
  created_at: string;
}

export interface TransferProposal {
  id: string;
  dataset: string;
  from_facility_id: string;
  to_facility_id: string;
  medicine_id: string;
  batch_id: string | null;
  quantity: number;
  reason: string;
  status: ProposalStatus | string;
  confidence: string;
  transit_days: number;
  estimated_arrival_date: string | null;
  recipient_stockout_date: string | null;
  batch_expiry_date: string | null;
  approved_by: string | null;
  created_at: string;
  updated_at: string;
  explanation: TransferExplanation | null;
  audit_logs: AuditLog[];
}

export interface FacilityDistance {
  from_facility_id: string;
  to_facility_id: string;
  distance_km: number;
  transport_hours: number;
  transport_days: number;
}

export interface ExplanationCitation {
  kind: string;
  id: string;
  label: string;
  detail: string;
}

export interface AssistantMessage {
  role: "user" | "assistant";
  content: string;
  intent?: string;
  confidence?: string;
  citations?: ExplanationCitation[];
  suggested_followups?: string[];
  llm_enhanced?: boolean;
}

export interface AssistantResponse {
  dataset: string;
  question: string;
  intent: string;
  answer: string;
  confidence: string;
  citations: ExplanationCitation[];
  suggested_followups: string[];
  llm_enhanced: boolean;
}
