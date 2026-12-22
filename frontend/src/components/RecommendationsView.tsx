import { useMemo, useState } from "react";
import {
  ArrowRight,
  Check,
  ChevronDown,
  ChevronUp,
  ClipboardCheck,
  HelpCircle,
  History,
  Pencil,
  Play,
  RefreshCw,
  ShoppingCart,
  Truck,
  X,
  XCircle,
} from "lucide-react";
import { api } from "../api";
import type {
  ActorRole,
  AuditLog,
  DatasetKey,
  Facility,
  Medicine,
  OptimizerPlan,
  PlanExplanation,
  ProcurementExplanation,
  ProcurementRecommendation,
  TransferExplanation,
  TransferProposal,
  TransferRecommendation,
} from "../types";
import {
  badgeClassForStatus,
  formatCurrency,
  formatDays,
  humanizeCode,
} from "../utils";

interface Props {
  dataset: DatasetKey;
  demandMultiplier: number;
  facilities: Facility[];
  medicines: Medicine[];
  plan: OptimizerPlan;
  planExplanation: PlanExplanation;
  proposals: TransferProposal[];
  auditLogs: AuditLog[];
  medicineFilter: string;
  onMedicineFilterChange: (medicineId: string) => void;
  onInspectPair: (facilityId: string, medicineId: string) => void;
  onWorkflowUpdated: () => Promise<void>;
  onInventoryMutated: () => void;
}

type RecSubTab = "queue" | "proposed" | "rejected" | "procurement" | "audit";

export function RecommendationsView({
  dataset,
  demandMultiplier,
  facilities,
  medicines,
  plan,
  planExplanation,
  proposals: queuedProposals,
  auditLogs,
  medicineFilter,
  onMedicineFilterChange,
  onInspectPair,
  onWorkflowUpdated,
  onInventoryMutated,
}: Props) {
  const [subTab, setSubTab] = useState<RecSubTab>("queue");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [auditActionFilter, setAuditActionFilter] = useState<string>("all");
  const [expandedIdx, setExpandedIdx] = useState<Record<string, boolean>>({});

  const [actorName, setActorName] = useState<string>("Dr. A. Sharma");
  const [actorRole, setActorRole] = useState<ActorRole>("Pharmacist");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draftQty, setDraftQty] = useState<string>("");
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  const facilityMap = useMemo(
    () => new Map(facilities.map((f) => [f.id, f])),
    [facilities],
  );
  const medicineMap = useMemo(
    () => new Map(medicines.map((m) => [m.id, m])),
    [medicines],
  );

  const transferExplMap = useMemo(() => {
    const map = new Map<number, TransferExplanation>();
    for (const item of planExplanation.transfer_explanations) {
      map.set(item.decision_index, item);
    }
    for (const item of planExplanation.rejected_explanations) {
      map.set(item.decision_index, item);
    }
    return map;
  }, [planExplanation]);

  const procurementExplMap = useMemo(() => {
    const map = new Map<string, ProcurementExplanation>();
    for (const item of planExplanation.procurement_explanations) {
      map.set(`${item.facility_id}::${item.medicine_id}`, item);
    }
    return map;
  }, [planExplanation]);

  const planProposals = useMemo(
    () =>
      medicineFilter === "all"
        ? plan.proposals
        : plan.proposals.filter((p) => p.medicine_id === medicineFilter),
    [plan.proposals, medicineFilter],
  );

  const rejected = useMemo(
    () =>
      medicineFilter === "all"
        ? plan.rejected
        : plan.rejected.filter((p) => p.medicine_id === medicineFilter),
    [plan.rejected, medicineFilter],
  );

  const procurement = useMemo(
    () =>
      medicineFilter === "all"
        ? plan.procurement
        : plan.procurement.filter((p) => p.medicine_id === medicineFilter),
    [plan.procurement, medicineFilter],
  );

  const filteredQueue = useMemo(() => {
    return queuedProposals.filter((p) => {
      if (medicineFilter !== "all" && p.medicine_id !== medicineFilter) return false;
      if (statusFilter !== "all" && p.status !== statusFilter) return false;
      return true;
    });
  }, [queuedProposals, medicineFilter, statusFilter]);

  const filteredAuditLogs = useMemo(() => {
    return auditLogs.filter((entry) => {
      if (auditActionFilter !== "all" && entry.action !== auditActionFilter) return false;
      return true;
    });
  }, [auditLogs, auditActionFilter]);

  const totalUnitsMoved = planProposals.reduce((acc, p) => acc + p.quantity, 0);
  const totalProcurementCost = procurement.reduce((acc, p) => acc + p.estimated_cost, 0);
  const pendingCount = queuedProposals.filter((p) => p.status === "pending").length;
  const approvedCount = queuedProposals.filter((p) => p.status === "approved").length;

  const toggleExpand = (key: string) => {
    setExpandedIdx((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const runMutation = async (key: string, fn: () => Promise<unknown>, mutatesInventory = false) => {
    setBusyKey(key);
    setActionError(null);
    try {
      await fn();
      if (mutatesInventory) {
        onInventoryMutated();
      } else {
        await onWorkflowUpdated();
      }
    } catch (err) {
      setActionError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyKey(null);
    }
  };

  const handleSyncPlan = () =>
    runMutation("sync", () =>
      api.syncProposals({
        dataset,
        medicine_id: medicineFilter === "all" ? undefined : medicineFilter,
        demand_multiplier: demandMultiplier,
        actor_name: actorName.trim() || "Optimizer Engine",
        actor_role: actorRole,
      }),
    );

  const renderExplanationDrawer = (expl: TransferExplanation) => (
    <div className="explain-drawer">
      <div style={{ fontSize: "0.86rem" }}>
        <strong>Summary:</strong> {expl.summary}
      </div>

      <div className="constraint-grid">
        {expl.constraints_checked.map((chk) => (
          <div key={chk.constraint} className={`constraint-item ${chk.passed ? "pass" : "fail"}`}>
            {chk.passed ? (
              <Check size={15} color="#15803d" style={{ flexShrink: 0, marginTop: 2 }} />
            ) : (
              <XCircle size={15} color="#dc2626" style={{ flexShrink: 0, marginTop: 2 }} />
            )}
            <div>
              <div style={{ fontWeight: 700, textTransform: "capitalize" }}>
                {humanizeCode(chk.constraint)}
              </div>
              <div style={{ color: "var(--text-secondary)" }}>{chk.detail}</div>
            </div>
          </div>
        ))}
      </div>

      <div className="factor-grid">
        {expl.key_factors.map((f) => (
          <div key={f.label} className="factor-box">
            <div className="factor-label">{f.label}</div>
            <div className="factor-value">{f.value}</div>
            <div className="factor-detail">{f.detail}</div>
          </div>
        ))}
      </div>

      <div className="meta-strip">
        <span><strong>Confidence rationale:</strong> {expl.confidence_rationale}</span>
      </div>
      <div
        style={{
          fontSize: "0.83rem",
          color: "#475569",
          background: "#f8fafc",
          padding: "8px 10px",
          borderRadius: 8,
          border: "1px solid var(--border)",
        }}
      >
        <strong>Counterfactual:</strong> {expl.counterfactual}
      </div>

      {expl.alternatives_considered.length > 0 && (
        <div>
          <div className="control-label" style={{ marginBottom: 4 }}>Other Donor Alternatives Evaluated</div>
          <div style={{ display: "flex", flexDirection: "column", gap: 4, fontSize: "0.81rem" }}>
            {expl.alternatives_considered.map((alt, i) => (
              <div key={`${alt.from_facility_id}-${i}`}>
                <strong>{alt.from_facility_name}</strong> ({humanizeCode(alt.reason_code)}): {alt.reason}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );

  const renderQueuedProposalCard = (prop: TransferProposal) => {
    const fromFac = facilityMap.get(prop.from_facility_id);
    const toFac = facilityMap.get(prop.to_facility_id);
    const med = medicineMap.get(prop.medicine_id);
    const unit = med?.unit ?? "units";
    const isExpanded = !!expandedIdx[prop.id];
    const isEditing = editingId === prop.id;
    const isBusy = busyKey?.startsWith(prop.id) ?? false;

    return (
      <div
        key={prop.id}
        className={`proposal-card ${
          prop.status === "approved" || prop.status === "executed"
            ? "approved"
            : prop.status === "rejected"
              ? "dismissed"
              : ""
        }`}
      >
        <div className="proposal-top">
          <div>
            <div className="route-title">
              <span className="badge badge-muted">{prop.id}</span>
              <span>{fromFac?.code ?? prop.from_facility_id}</span>
              <ArrowRight size={15} color="#64748b" />
              <span>{toFac?.code ?? prop.to_facility_id}</span>
              <span>· {prop.quantity} {unit}</span>
              <span style={{ color: "var(--primary)" }}>{med?.name ?? prop.medicine_id}</span>
              <span className={badgeClassForStatus(prop.status)}>{prop.status}</span>
              <span className={badgeClassForStatus(prop.confidence === "High" ? "positive" : prop.confidence === "Medium" ? "warning" : "critical")}>
                {prop.confidence} confidence
              </span>
            </div>

            <div className="meta-strip" style={{ marginTop: 6 }}>
              <span>Donor: <strong>{fromFac?.name ?? prop.from_facility_id}</strong></span>
              <span>Recipient: <strong>{toFac?.name ?? prop.to_facility_id}</strong></span>
              <span>Transit: <strong>{prop.transit_days.toFixed(2)}d</strong></span>
              {prop.batch_expiry_date && <span>Batch expiry: <strong>{prop.batch_expiry_date}</strong></span>}
              {prop.approved_by && <span>Approved by: <strong>{prop.approved_by}</strong></span>}
            </div>
          </div>

          <div className="filter-row">
            {(prop.status === "pending" || prop.status === "approved") && (
              <>
                {isEditing ? (
                  <>
                    <input
                      type="number"
                      min={1}
                      className="input"
                      style={{ width: 84, padding: "4px 8px" }}
                      value={draftQty}
                      onChange={(e) => setDraftQty(e.target.value)}
                      aria-label="Edit transfer quantity"
                    />
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      disabled={isBusy}
                      onClick={() => {
                        const qty = Number.parseInt(draftQty, 10);
                        if (!Number.isFinite(qty) || qty <= 0) {
                          setActionError("Enter a valid positive integer quantity.");
                          return;
                        }
                        runMutation(`${prop.id}-qty`, async () => {
                          await api.editProposalQuantity(prop.id, {
                            quantity: qty,
                            actor_name: actorName.trim() || "Pharmacist",
                            actor_role: actorRole,
                          });
                          setEditingId(null);
                        });
                      }}
                    >
                      Save
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => setEditingId(null)}
                    >
                      Cancel
                    </button>
                  </>
                ) : (
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={isBusy}
                    onClick={() => {
                      setEditingId(prop.id);
                      setDraftQty(String(prop.quantity));
                    }}
                  >
                    <Pencil size={13} /> Edit Qty
                  </button>
                )}
              </>
            )}

            {prop.status === "pending" && (
              <button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={isBusy}
                onClick={() =>
                  runMutation(`${prop.id}-approve`, () =>
                    api.approveProposal(prop.id, {
                      actor_name: actorName.trim() || "Pharmacist",
                      actor_role: actorRole,
                    }),
                  )
                }
              >
                <Check size={14} /> Approve
              </button>
            )}

            {prop.status === "approved" && (
              <button
                type="button"
                className="btn btn-primary btn-sm"
                disabled={isBusy}
                onClick={() =>
                  runMutation(
                    `${prop.id}-execute`,
                    () =>
                      api.executeProposal(prop.id, {
                        actor_name: actorName.trim() || "Admin",
                        actor_role: actorRole,
                      }),
                    true,
                  )
                }
              >
                <Play size={14} /> Execute Transfer
              </button>
            )}

            {(prop.status === "pending" || prop.status === "approved") && (
              <button
                type="button"
                className="btn btn-sm"
                disabled={isBusy}
                onClick={() =>
                  runMutation(`${prop.id}-reject`, () =>
                    api.rejectProposal(prop.id, {
                      actor_name: actorName.trim() || "Pharmacist",
                      actor_role: actorRole,
                    }),
                  )
                }
              >
                <X size={14} /> Reject
              </button>
            )}

            <button
              type="button"
              className="btn btn-sm"
              onClick={() => onInspectPair(prop.to_facility_id, prop.medicine_id)}
            >
              Inspect Recipient
            </button>

            <button
              type="button"
              className="btn btn-sm"
              onClick={() => toggleExpand(prop.id)}
            >
              <HelpCircle size={14} /> Details
              {isExpanded ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
            </button>
          </div>
        </div>

        <div style={{ fontSize: "0.87rem", color: "var(--text-secondary)" }}>
          {prop.explanation?.headline ? <strong>{prop.explanation.headline}: </strong> : null}
          {prop.reason}
        </div>

        {isExpanded && (
          <>
            {prop.explanation && renderExplanationDrawer(prop.explanation)}

            {prop.audit_logs.length > 0 && (
              <div className="explain-drawer">
                <div className="control-label">Proposal Audit Trail ({prop.audit_logs.length})</div>
                <div className="table-wrap">
                  <table>
                    <thead>
                      <tr>
                        <th>Action</th>
                        <th>Actor</th>
                        <th>Qty Change</th>
                        <th>Details</th>
                        <th>Timestamp</th>
                      </tr>
                    </thead>
                    <tbody>
                      {prop.audit_logs.map((log) => (
                        <tr key={log.id}>
                          <td><span className={badgeClassForStatus(log.action)}>{log.action}</span></td>
                          <td>{log.actor_name} ({log.actor_role})</td>
                          <td>
                            {log.previous_qty !== null && log.new_qty !== null
                              ? `${log.previous_qty} → ${log.new_qty}`
                              : log.new_qty ?? "—"}
                          </td>
                          <td>{log.details}</td>
                          <td style={{ whiteSpace: "nowrap", fontSize: "0.78rem", color: "var(--text-muted)" }}>
                            {new Date(log.created_at).toLocaleString()}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </>
        )}
      </div>
    );
  };

  const renderPlanTransferCard = (rec: TransferRecommendation) => {
    const expl = transferExplMap.get(rec.decision_index);
    const key = `plan-${rec.decision_index}`;
    const isExpanded = !!expandedIdx[key];

    return (
      <div key={rec.decision_index} className="proposal-card">
        <div className="proposal-top">
          <div>
            <div className="route-title">
              <span className="badge badge-muted">#{rec.decision_index}</span>
              <span>{rec.from_facility_code}</span>
              <ArrowRight size={15} color="#64748b" />
              <span>{rec.to_facility_code}</span>
              <span>· {rec.quantity} {rec.medicine_unit}</span>
              <span style={{ color: "var(--primary)" }}>{rec.medicine_name}</span>
              <span className={badgeClassForStatus(rec.criticality)}>{rec.criticality}</span>
              <span className={badgeClassForStatus(rec.confidence === "High" ? "positive" : rec.confidence === "Medium" ? "warning" : "critical")}>
                {rec.confidence} confidence
              </span>
            </div>
            <div className="meta-strip" style={{ marginTop: 6 }}>
              <span>Donor: <strong>{rec.from_facility_name}</strong></span>
              <span>Recipient: <strong>{rec.to_facility_name}</strong></span>
              {rec.batch_number && (
                <span>
                  FEFO Batch: <strong>{rec.batch_number}</strong> (exp {rec.batch_expiry_date}, {rec.days_until_expiry}d)
                </span>
              )}
              {rec.transit_days !== null && (
                <span>Transit: <strong>{rec.transit_days.toFixed(2)}d</strong> ({rec.distance_km?.toFixed(1)} km)</span>
              )}
              <span>Reason: <strong>{humanizeCode(rec.reason_code)}</strong></span>
            </div>
          </div>

          <div className="filter-row">
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => onInspectPair(rec.to_facility_id, rec.medicine_id)}
            >
              Inspect Recipient
            </button>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => toggleExpand(key)}
            >
              <HelpCircle size={14} /> Why?
              {isExpanded ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
            </button>
          </div>
        </div>

        <div style={{ fontSize: "0.87rem", color: "var(--text-secondary)" }}>
          {expl?.headline ? <strong>{expl.headline}: </strong> : null}
          {rec.reason}
        </div>

        <div className="stock-delta-grid">
          <div className="stock-box">
            <div style={{ display: "flex", justifyContent: "space-between" }}>
              <span>Donor ({rec.from_facility_code}) stock</span>
              <strong>{rec.donor_stock_before} → {rec.donor_stock_after} {rec.medicine_unit}</strong>
            </div>
            <div style={{ fontSize: "0.75rem", color: "var(--text-muted)", marginTop: 2 }}>
              14d safety floor: {rec.donor_safety_stock} {rec.medicine_unit}
            </div>
            <div className="progress-track">
              <div
                className="progress-fill"
                style={{
                  width: `${Math.min(100, (rec.donor_stock_after / Math.max(1, rec.donor_stock_before)) * 100)}%`,
                  background: rec.respects_safety_stock ? "#0f766e" : "#dc2626",
                }}
              />
            </div>
          </div>

          <div className="stock-box">
            <div style={{ display: "flex", justifyContent: "space-between" }}>
              <span>Recipient ({rec.to_facility_code}) stock</span>
              <strong>{rec.recipient_stock_before} → {rec.recipient_stock_after} {rec.medicine_unit}</strong>
            </div>
            <div style={{ fontSize: "0.75rem", color: "var(--text-muted)", marginTop: 2 }}>
              Stockout before transfer: {formatDays(rec.recipient_days_to_stockout)} · 14d floor: {rec.recipient_safety_stock}
            </div>
            <div className="progress-track">
              <div
                className="progress-fill"
                style={{
                  width: `${Math.min(100, (rec.recipient_stock_after / Math.max(1, rec.recipient_safety_stock)) * 100)}%`,
                  background: "#0369a1",
                }}
              />
            </div>
          </div>
        </div>

        {isExpanded && expl && renderExplanationDrawer(expl)}
      </div>
    );
  };

  const renderProcurementCard = (item: ProcurementRecommendation) => {
    const expl = procurementExplMap.get(`${item.facility_id}::${item.medicine_id}`);
    return (
      <div key={`${item.facility_id}-${item.medicine_id}`} className="proposal-card">
        <div className="proposal-top">
          <div>
            <div className="route-title">
              <span className={badgeClassForStatus(item.urgency)}>{item.urgency}</span>
              <span>Order {item.recommended_order_qty} {item.medicine_unit}</span>
              <span style={{ color: "var(--primary)" }}>{item.medicine_name}</span>
              <span>for {item.facility_name}</span>
            </div>
            <div className="meta-strip" style={{ marginTop: 6 }}>
              <span>Order by: <strong>{item.order_by_date}</strong></span>
              <span>Est. cost: <strong>{formatCurrency(item.estimated_cost)}</strong></span>
              <span>Lead time: <strong>{item.supplier_lead_time_days}d</strong></span>
              <span>Stock after transfers: <strong>{item.stock_after_transfers} {item.medicine_unit}</strong></span>
              <span>Cover after transfers: <strong>{formatDays(item.days_of_cover_after_transfers)}</strong></span>
            </div>
          </div>

          <button
            type="button"
            className="btn btn-sm"
            onClick={() => onInspectPair(item.facility_id, item.medicine_id)}
          >
            Inspect Pair
          </button>
        </div>

        <div style={{ fontSize: "0.86rem", color: "var(--text-secondary)" }}>
          {expl ? (
            <>
              <div><strong>{expl.headline}:</strong> {expl.summary}</div>
              <div style={{ marginTop: 6, fontSize: "0.82rem", color: "var(--text-muted)" }}>
                <strong>Counterfactual:</strong> {expl.counterfactual}
              </div>
            </>
          ) : (
            item.reason
          )}
        </div>
      </div>
    );
  };

  return (
    <div className="stack-lg">
      {/* Plan KPI Summary */}
      <div className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-header">
            <span>Approval Queue</span>
            <ClipboardCheck size={16} color="#0f766e" />
          </div>
          <div className="kpi-value">{queuedProposals.length}</div>
          <div className="kpi-foot">
            {pendingCount} pending · {approvedCount} approved for dispatch
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-header">
            <span>Optimizer Proposals</span>
            <Truck size={16} color="#0369a1" />
          </div>
          <div className="kpi-value">{planProposals.length}</div>
          <div className="kpi-foot">
            {totalUnitsMoved.toLocaleString()} units movable · {rejected.length} rejected
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-header">
            <span>External Procurement</span>
            <ShoppingCart size={16} color="#d97706" />
          </div>
          <div className="kpi-value">{procurement.length} orders</div>
          <div className="kpi-foot">Est. spend {formatCurrency(totalProcurementCost)}</div>
        </div>

        <div className="kpi-card">
          <div className="kpi-header">
            <span>Audit Log Events</span>
            <History size={16} color="#475569" />
          </div>
          <div className="kpi-value">{auditLogs.length}</div>
          <div className="kpi-foot">Anchor {plan.anchor_date} · {plan.safety_stock_days}d policy</div>
        </div>
      </div>

      {/* Actor & Sync Bar */}
      <div className="card">
        <div className="card-header">
          <div className="subtabs">
            <button
              type="button"
              className={`subtab ${subTab === "queue" ? "active" : ""}`}
              onClick={() => setSubTab("queue")}
            >
              Approval Queue ({filteredQueue.length})
            </button>
            <button
              type="button"
              className={`subtab ${subTab === "proposed" ? "active" : ""}`}
              onClick={() => setSubTab("proposed")}
            >
              Optimizer Plan ({planProposals.length})
            </button>
            <button
              type="button"
              className={`subtab ${subTab === "rejected" ? "active" : ""}`}
              onClick={() => setSubTab("rejected")}
            >
              Rejected ({rejected.length})
            </button>
            <button
              type="button"
              className={`subtab ${subTab === "procurement" ? "active" : ""}`}
              onClick={() => setSubTab("procurement")}
            >
              Procurement ({procurement.length})
            </button>
            <button
              type="button"
              className={`subtab ${subTab === "audit" ? "active" : ""}`}
              onClick={() => setSubTab("audit")}
            >
              Audit Log ({filteredAuditLogs.length})
            </button>
          </div>

          <div className="filter-row">
            <select
              className="select"
              aria-label="Filter recommendations by medicine"
              value={medicineFilter}
              onChange={(e) => onMedicineFilterChange(e.target.value)}
            >
              <option value="all">All medicines</option>
              {medicines.map((med) => (
                <option key={med.id} value={med.id}>
                  {med.code} — {med.name}
                </option>
              ))}
            </select>

            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={busyKey === "sync"}
              onClick={handleSyncPlan}
            >
              <RefreshCw size={14} />
              {busyKey === "sync" ? "Syncing…" : "Sync Plan to Queue"}
            </button>
          </div>
        </div>

        <div className="card-body stack-lg" style={{ gap: 10 }}>
          <div className="filter-row" style={{ justifyContent: "space-between" }}>
            <div className="filter-row">
              <span className="control-label">Reviewer</span>
              <input
                type="text"
                className="input"
                value={actorName}
                onChange={(e) => setActorName(e.target.value)}
                placeholder="Reviewer name"
                aria-label="Reviewer name"
              />
              <select
                className="select"
                value={actorRole}
                onChange={(e) => setActorRole(e.target.value as ActorRole)}
                aria-label="Reviewer role"
              >
                <option value="Pharmacist">Pharmacist</option>
                <option value="Admin">Admin</option>
              </select>
            </div>

            {subTab === "queue" && (
              <select
                className="select"
                aria-label="Filter queue by status"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
              >
                <option value="all">All statuses</option>
                <option value="pending">Pending</option>
                <option value="approved">Approved</option>
                <option value="executed">Executed</option>
                <option value="rejected">Rejected</option>
              </select>
            )}

            {subTab === "audit" && (
              <select
                className="select"
                aria-label="Filter audit logs by action"
                value={auditActionFilter}
                onChange={(e) => setAuditActionFilter(e.target.value)}
              >
                <option value="all">All actions</option>
                <option value="proposed">Proposed</option>
                <option value="edited">Edited</option>
                <option value="approved">Approved</option>
                <option value="rejected">Rejected</option>
                <option value="executed">Executed</option>
              </select>
            )}
          </div>

          <div style={{ fontSize: "0.86rem", color: "var(--text-secondary)" }}>
            {planExplanation.executive_summary}
          </div>

          {actionError && <div className="error-box" style={{ padding: 10 }}>{actionError}</div>}
        </div>
      </div>

      {/* Sub-tab Body */}
      <div className="stack-lg" style={{ gap: 12 }}>
        {subTab === "queue" &&
          (filteredQueue.length === 0 ? (
            <div className="empty-box">
              No queued proposals match this filter. Click <strong>Sync Plan to Queue</strong> to persist optimizer recommendations for review.
            </div>
          ) : (
            filteredQueue.map((prop) => renderQueuedProposalCard(prop))
          ))}

        {subTab === "proposed" &&
          (planProposals.length === 0 ? (
            <div className="empty-box">No transfer proposals match this filter.</div>
          ) : (
            planProposals.map((rec) => renderPlanTransferCard(rec))
          ))}

        {subTab === "rejected" &&
          (rejected.length === 0 ? (
            <div className="empty-box">No rejected candidates match this filter.</div>
          ) : (
            rejected.map((rec) => renderPlanTransferCard(rec))
          ))}

        {subTab === "procurement" &&
          (procurement.length === 0 ? (
            <div className="empty-box">No external procurement needed for this filter.</div>
          ) : (
            procurement.map((item) => renderProcurementCard(item))
          ))}

        {subTab === "audit" && (
          <div className="card">
            <div className="table-wrap">
              {filteredAuditLogs.length === 0 ? (
                <div className="card-body">No audit log events recorded yet for this dataset.</div>
              ) : (
                <table>
                  <thead>
                    <tr>
                      <th>Action</th>
                      <th>Proposal</th>
                      <th>Actor</th>
                      <th>Quantity</th>
                      <th>Details</th>
                      <th>Timestamp</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filteredAuditLogs.map((log) => (
                      <tr key={log.id}>
                        <td><span className={badgeClassForStatus(log.action)}>{log.action}</span></td>
                        <td><code>{log.proposal_id ?? "—"}</code></td>
                        <td>{log.actor_name} <span style={{ color: "var(--text-muted)" }}>({log.actor_role})</span></td>
                        <td>
                          {log.previous_qty !== null && log.new_qty !== null
                            ? `${log.previous_qty} → ${log.new_qty}`
                            : log.new_qty ?? "—"}
                        </td>
                        <td>{log.details}</td>
                        <td style={{ whiteSpace: "nowrap", fontSize: "0.78rem", color: "var(--text-muted)" }}>
                          {new Date(log.created_at).toLocaleString()}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
