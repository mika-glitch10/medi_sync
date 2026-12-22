import type {
  ActorRole,
  AssistantResponse,
  AuditLog,
  BatchExpiry,
  DatasetKey,
  DatasetSummary,
  ExpirySummary,
  Facility,
  FacilityDistance,
  Medicine,
  OptimizerPlan,
  PairExplanation,
  PlanExplanation,
  StockoutForecast,
  TransferProposal,
} from "./types";

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.replace(/\/$/, "") ?? "";

async function request<T>(path: string, params?: Record<string, string | number | boolean | undefined>): Promise<T> {
  const url = new URL(`${API_BASE}${path}`, window.location.origin);
  if (params) {
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== null && value !== "") {
        url.searchParams.set(key, String(value));
      }
    }
  }
  const res = await fetch(url.pathname + url.search);
  if (!res.ok) {
    const detail = await res.text();
    throw new Error(`API ${res.status}: ${detail || res.statusText}`);
  }
  return res.json() as Promise<T>;
}

async function mutate<T>(path: string, method: "POST" | "PATCH", body: unknown): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const parsed = (await res.json()) as { detail?: string };
      if (parsed.detail) msg = parsed.detail;
    } catch {
      const text = await res.text();
      if (text) msg = text;
    }
    throw new Error(msg);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => request<{ status: string; service: string }>("/api/health"),

  datasetSummary: (dataset: DatasetKey) =>
    request<DatasetSummary>(`/api/datasets/${dataset}/summary`),

  facilities: (dataset: DatasetKey) =>
    request<Facility[]>("/api/facilities", { dataset }),

  medicines: (dataset: DatasetKey) =>
    request<Medicine[]>("/api/medicines", { dataset }),

  forecasts: (dataset: DatasetKey, demandMultiplier: number) =>
    request<StockoutForecast[]>("/api/forecast", {
      dataset,
      demand_multiplier: demandMultiplier,
      include_series: false,
    }),

  pairForecast: (
    facilityId: string,
    medicineId: string,
    dataset: DatasetKey,
    demandMultiplier: number,
    horizonDays = 30,
    historyDays = 30,
  ) =>
    request<StockoutForecast>(`/api/forecast/${facilityId}/${medicineId}`, {
      dataset,
      demand_multiplier: demandMultiplier,
      horizon_days: horizonDays,
      history_days: historyDays,
    }),

  expiryBatches: (
    dataset: DatasetKey,
    demandMultiplier: number,
    options?: { facilityId?: string; medicineId?: string; atRiskOnly?: boolean },
  ) =>
    request<BatchExpiry[]>("/api/expiry", {
      dataset,
      demand_multiplier: demandMultiplier,
      facility_id: options?.facilityId,
      medicine_id: options?.medicineId,
      at_risk_only: options?.atRiskOnly,
    }),

  expirySummary: (dataset: DatasetKey, demandMultiplier: number) =>
    request<ExpirySummary>("/api/expiry/summary", {
      dataset,
      demand_multiplier: demandMultiplier,
    }),

  optimizerPlan: (dataset: DatasetKey, demandMultiplier: number, medicineId?: string) =>
    request<OptimizerPlan>("/api/optimizer/plan", {
      dataset,
      demand_multiplier: demandMultiplier,
      medicine_id: medicineId,
    }),

  explainPlan: (dataset: DatasetKey, demandMultiplier: number, medicineId?: string) =>
    request<PlanExplanation>("/api/explain/plan", {
      dataset,
      demand_multiplier: demandMultiplier,
      medicine_id: medicineId,
      use_llm: false,
    }),

  explainPair: (
    facilityId: string,
    medicineId: string,
    dataset: DatasetKey,
    demandMultiplier: number,
  ) =>
    request<PairExplanation>(`/api/explain/pair/${facilityId}/${medicineId}`, {
      dataset,
      demand_multiplier: demandMultiplier,
      use_llm: false,
    }),

  proposals: (
    dataset: DatasetKey,
    options?: { status?: string; medicineId?: string },
  ) =>
    request<TransferProposal[]>("/api/proposals", {
      dataset,
      status: options?.status,
      medicine_id: options?.medicineId,
    }),

  syncProposals: (payload: {
    dataset: DatasetKey;
    medicine_id?: string;
    demand_multiplier: number;
    actor_name: string;
    actor_role: ActorRole;
  }) => mutate<TransferProposal[]>("/api/proposals/sync", "POST", payload),

  editProposalQuantity: (
    proposalId: string,
    payload: { quantity: number; actor_name: string; actor_role: ActorRole; note?: string },
  ) => mutate<TransferProposal>(`/api/proposals/${proposalId}/quantity`, "PATCH", payload),

  approveProposal: (
    proposalId: string,
    payload: { actor_name: string; actor_role: ActorRole; note?: string },
  ) => mutate<TransferProposal>(`/api/proposals/${proposalId}/approve`, "POST", payload),

  rejectProposal: (
    proposalId: string,
    payload: { actor_name: string; actor_role: ActorRole; note?: string },
  ) => mutate<TransferProposal>(`/api/proposals/${proposalId}/reject`, "POST", payload),

  executeProposal: (
    proposalId: string,
    payload: { actor_name: string; actor_role: ActorRole; note?: string },
  ) => mutate<TransferProposal>(`/api/proposals/${proposalId}/execute`, "POST", payload),

  auditLogs: (
    dataset: DatasetKey,
    options?: { proposalId?: string; action?: string; limit?: number },
  ) =>
    request<AuditLog[]>("/api/audit", {
      dataset,
      proposal_id: options?.proposalId,
      action: options?.action,
      limit: options?.limit,
    }),

  distances: (dataset: DatasetKey) =>
    request<FacilityDistance[]>("/api/distances", { dataset }),

  askAssistant: (payload: {
    question: string;
    dataset: DatasetKey;
    demand_multiplier: number;
    use_llm: boolean;
    history: Array<{ role: string; content: string }>;
  }) => mutate<AssistantResponse>("/api/explain/ask", "POST", payload),

  resetDemo: () =>
    mutate<{ status: string; summary: Record<string, Record<string, number>> }>(
      "/api/demo/reset",
      "POST",
      {},
    ),
};
