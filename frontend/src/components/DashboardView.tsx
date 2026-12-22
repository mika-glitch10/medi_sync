import { useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Building2,
  Package,
  Truck,
} from "lucide-react";
import type {
  BatchExpiry,
  DatasetSummary,
  ExpirySummary,
  Facility,
  Medicine,
  OptimizerPlan,
  PairRiskScore,
  PlanExplanation,
  StockoutForecast,
} from "../types";
import {
  badgeClassForStatus,
  formatCurrency,
  formatDays,
  humanizeCode,
} from "../utils";

interface Props {
  summary: DatasetSummary;
  facilities: Facility[];
  medicines: Medicine[];
  forecasts: StockoutForecast[];
  expirySummary: ExpirySummary;
  atRiskBatches: BatchExpiry[];
  plan: OptimizerPlan;
  planExplanation: PlanExplanation;
  onSelectPair: (facilityId: string, medicineId: string) => void;
  onGoRecommendations: () => void;
}

export function DashboardView({
  summary,
  facilities,
  medicines,
  forecasts,
  expirySummary,
  atRiskBatches,
  plan,
  planExplanation,
  onSelectPair,
  onGoRecommendations,
}: Props) {
  const [severityFilter, setSeverityFilter] = useState<string>("all");
  const [facilityFilter, setFacilityFilter] = useState<string>("all");
  const [medicineFilter, setMedicineFilter] = useState<string>("all");

  const criticalForecasts = useMemo(
    () =>
      forecasts
        .filter((f) => f.days_to_stockout !== null && f.days_to_stockout <= 14)
        .sort((a, b) => (a.days_to_stockout ?? 999) - (b.days_to_stockout ?? 999)),
    [forecasts],
  );

  const criticalCount = forecasts.filter((f) => f.stock_status === "critical").length;
  const lowCount = forecasts.filter((f) => f.stock_status === "low").length;
  const totalTransferUnits = plan.proposals.reduce((acc, p) => acc + p.quantity, 0);

  const pairLookup = useMemo(() => {
    const map = new Map<string, PairRiskScore>();
    for (const item of expirySummary.pair_risk_scores) {
      map.set(`${item.facility_id}::${item.medicine_id}`, item);
    }
    return map;
  }, [expirySummary]);

  const filteredRisks = useMemo(() => {
    return expirySummary.pair_risk_scores.filter((item) => {
      if (severityFilter !== "all" && item.severity !== severityFilter) return false;
      if (facilityFilter !== "all" && item.facility_id !== facilityFilter) return false;
      if (medicineFilter !== "all" && item.medicine_id !== medicineFilter) return false;
      return true;
    });
  }, [expirySummary, severityFilter, facilityFilter, medicineFilter]);

  const isCompactMatrix = facilities.length <= 4 && medicines.length <= 6;

  return (
    <div className="stack-lg">
      {/* KPI Strip */}
      <div className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-header">
            <span>Network Inventory</span>
            <Building2 size={16} color="#0f766e" />
          </div>
          <div className="kpi-value">{summary.total_units.toLocaleString()}</div>
          <div className="kpi-foot">
            {summary.facilities} facilities · {summary.medicines} medicines · {summary.batches} batches
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-header">
            <span>Stockout Alerts</span>
            <AlertTriangle size={16} color="#dc2626" />
          </div>
          <div className="kpi-value">{criticalCount + lowCount}</div>
          <div className="kpi-foot">
            {criticalCount} critical (&le;7d) · {lowCount} below 14d safety floor
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-header">
            <span>Expiry Exposure</span>
            <Package size={16} color="#d97706" />
          </div>
          <div className="kpi-value">{expirySummary.total_units_at_risk.toLocaleString()} units</div>
          <div className="kpi-foot">
            {formatCurrency(expirySummary.total_value_at_risk)} at risk across {expirySummary.wasted_batches} batches
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-header">
            <span>AI Redistribution Plan</span>
            <Truck size={16} color="#0369a1" />
          </div>
          <div className="kpi-value">{plan.proposal_count} transfers</div>
          <div className="kpi-foot">
            {totalTransferUnits.toLocaleString()} units moved · {plan.procurement_count} supplier orders
          </div>
        </div>
      </div>

      {/* Executive Summary Banner */}
      <div className="banner">
        <div className="banner-text">
          <strong>Plan Summary ({plan.anchor_date}):</strong> {planExplanation.executive_summary}
        </div>
        <button type="button" className="btn btn-primary" onClick={onGoRecommendations}>
          Review Recommendations <ArrowRight size={15} />
        </button>
      </div>

      {/* Risk Matrix or Filterable Risk Table */}
      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">
              <Activity size={17} color="#0f766e" />
              {isCompactMatrix ? "Facility × Medicine Risk Matrix" : "Network Risk Explorer"}
            </h2>
            <div className="card-subtitle">
              Click any facility–medicine cell or row to open demand forecasts, FEFO batches, and explainability.
            </div>
          </div>

          <div className="filter-row">
            <select
              className="select"
              aria-label="Filter by severity"
              value={severityFilter}
              onChange={(e) => setSeverityFilter(e.target.value)}
            >
              <option value="all">All severities</option>
              <option value="critical">Critical</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </select>

            {!isCompactMatrix && (
              <>
                <select
                  className="select"
                  aria-label="Filter by facility"
                  value={facilityFilter}
                  onChange={(e) => setFacilityFilter(e.target.value)}
                >
                  <option value="all">All facilities</option>
                  {facilities.map((fac) => (
                    <option key={fac.id} value={fac.id}>
                      {fac.code} — {fac.name}
                    </option>
                  ))}
                </select>
                <select
                  className="select"
                  aria-label="Filter by medicine"
                  value={medicineFilter}
                  onChange={(e) => setMedicineFilter(e.target.value)}
                >
                  <option value="all">All medicines</option>
                  {medicines.map((med) => (
                    <option key={med.id} value={med.id}>
                      {med.code} — {med.name}
                    </option>
                  ))}
                </select>
              </>
            )}
          </div>
        </div>

        <div className="card-body">
          {isCompactMatrix ? (
            <div className="matrix-grid">
              <table>
                <thead>
                  <tr>
                    <th>Facility</th>
                    {medicines.map((med) => (
                      <th key={med.id}>
                        {med.code} · {med.name.replace(/^Medicine [A-Z]\s*/, "")}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {facilities.map((fac) => (
                    <tr key={fac.id}>
                      <td>
                        <div style={{ fontWeight: 700 }}>{fac.name}</div>
                        <div style={{ fontSize: "0.76rem", color: "var(--text-muted)" }}>
                          {fac.type} · Cap {fac.storage_capacity}
                        </div>
                      </td>
                      {medicines.map((med) => {
                        const cell = pairLookup.get(`${fac.id}::${med.id}`);
                        if (!cell) return <td key={med.id}>—</td>;
                        if (severityFilter !== "all" && cell.severity !== severityFilter) {
                          return (
                            <td key={med.id} style={{ opacity: 0.35 }}>
                              Filtered
                            </td>
                          );
                        }
                        return (
                          <td key={med.id}>
                            <button
                              type="button"
                              className={`matrix-cell sev-${cell.severity}`}
                              onClick={() => onSelectPair(fac.id, med.id)}
                            >
                              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                                <strong>{cell.current_stock} {med.unit}</strong>
                                <span className={badgeClassForStatus(cell.severity)}>{cell.severity}</span>
                              </div>
                              <div style={{ fontSize: "0.76rem", color: "var(--text-secondary)", marginTop: 4 }}>
                                Cover: {formatDays(cell.days_to_stockout)}
                              </div>
                              {cell.estimated_units_wasted > 0 && (
                                <div style={{ fontSize: "0.74rem", color: "#b45309", marginTop: 2 }}>
                                  Waste risk: {cell.estimated_units_wasted} {med.unit}
                                </div>
                              )}
                            </button>
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Facility</th>
                    <th>Medicine</th>
                    <th>Stock</th>
                    <th>Cover</th>
                    <th>Status</th>
                    <th>Waste Risk</th>
                    <th>Risk Score</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredRisks.slice(0, 25).map((item) => (
                    <tr
                      key={`${item.facility_id}-${item.medicine_id}`}
                      className="clickable-row"
                      onClick={() => onSelectPair(item.facility_id, item.medicine_id)}
                    >
                      <td>
                        <strong>{item.facility_code}</strong> · {item.facility_name}
                      </td>
                      <td>
                        <strong>{item.medicine_code}</strong> · {item.medicine_name}
                      </td>
                      <td>{item.current_stock}</td>
                      <td>{formatDays(item.days_to_stockout)}</td>
                      <td>
                        <span className={badgeClassForStatus(item.stock_status)}>
                          {item.stock_status}
                        </span>
                      </td>
                      <td>{item.estimated_units_wasted > 0 ? `${item.estimated_units_wasted} u` : "—"}</td>
                      <td>
                        <span className={badgeClassForStatus(item.severity)}>
                          {item.risk_score.toFixed(0)} · {item.severity}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {/* Two-Column Action Tables */}
      <div className="two-col">
        <div className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">Imminent Stockout Watchlist</h3>
              <div className="card-subtitle">Pairs projected below the 14-day safety stock window</div>
            </div>
          </div>
          <div className="table-wrap">
            {criticalForecasts.length === 0 ? (
              <div className="card-body">No pairs are below 14 days of cover under current demand.</div>
            ) : (
              <table>
                <thead>
                  <tr>
                    <th>Facility / Medicine</th>
                    <th>Stock</th>
                    <th>Burn/d</th>
                    <th>Cover</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {criticalForecasts.slice(0, 8).map((row) => (
                    <tr
                      key={`${row.facility_id}-${row.medicine_id}`}
                      className="clickable-row"
                      onClick={() => onSelectPair(row.facility_id, row.medicine_id)}
                    >
                      <td>
                        <div style={{ fontWeight: 600 }}>{row.facility_name}</div>
                        <div style={{ fontSize: "0.76rem", color: "var(--text-muted)" }}>
                          {row.medicine_name}
                        </div>
                      </td>
                      <td>
                        {row.current_stock} {row.medicine_unit}
                      </td>
                      <td>{row.forecast_daily_demand.toFixed(2)}</td>
                      <td>
                        <strong>{formatDays(row.days_to_stockout)}</strong>
                      </td>
                      <td>
                        <span className={badgeClassForStatus(row.stock_status)}>
                          {row.stock_status}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <div>
              <h3 className="card-title">FEFO Near-Expiry Wastage Risks</h3>
              <div className="card-subtitle">Batches projected to expire before full consumption</div>
            </div>
          </div>
          <div className="table-wrap">
            {atRiskBatches.length === 0 ? (
              <div className="card-body">No at-risk or wasted batches detected.</div>
            ) : (
              <table>
                <thead>
                  <tr>
                    <th>Batch / Location</th>
                    <th>Expires</th>
                    <th>Wasted</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {atRiskBatches.slice(0, 8).map((batch) => (
                    <tr
                      key={batch.batch_id}
                      className="clickable-row"
                      onClick={() => onSelectPair(batch.facility_id, batch.medicine_id)}
                    >
                      <td>
                        <div style={{ fontWeight: 600 }}>
                          {batch.batch_number} · {batch.medicine_code}
                        </div>
                        <div style={{ fontSize: "0.76rem", color: "var(--text-muted)" }}>
                          {batch.facility_name}
                        </div>
                      </td>
                      <td>
                        <div>{batch.days_until_expiry}d</div>
                        <div style={{ fontSize: "0.74rem", color: "var(--text-muted)" }}>
                          {batch.expiry_date}
                        </div>
                      </td>
                      <td>
                        <strong>{batch.estimated_units_wasted}</strong> {batch.medicine_unit}
                        <div style={{ fontSize: "0.74rem", color: "var(--text-muted)" }}>
                          {formatCurrency(batch.estimated_value_at_risk)}
                        </div>
                      </td>
                      <td>
                        <span className={badgeClassForStatus(batch.expiry_risk)}>
                          {humanizeCode(batch.recommended_action)}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
