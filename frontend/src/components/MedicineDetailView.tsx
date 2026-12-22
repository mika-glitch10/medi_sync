import { useEffect, useMemo, useState } from "react";
import {
  AlertCircle,
  ArrowRight,
  CalendarClock,
  CheckCircle2,
  Layers,
  TrendingDown,
} from "lucide-react";
import { api } from "../api";
import type {
  BatchExpiry,
  DatasetKey,
  Facility,
  Medicine,
  PairExplanation,
  StockoutForecast,
} from "../types";
import {
  badgeClassForStatus,
  formatCurrency,
  formatDays,
  humanizeCode,
} from "../utils";
import { ForecastChart } from "./ForecastChart";

interface Props {
  dataset: DatasetKey;
  demandMultiplier: number;
  facilities: Facility[];
  medicines: Medicine[];
  forecasts: StockoutForecast[];
  selectedFacilityId: string;
  selectedMedicineId: string;
  onSelectPair: (facilityId: string, medicineId: string) => void;
  onGoRecommendations: (medicineId?: string) => void;
}

const DOT_COLOR: Record<string, string> = {
  critical: "#dc2626",
  low: "#d97706",
  healthy: "#15803d",
  surplus: "#0f766e",
};

export function MedicineDetailView({
  dataset,
  demandMultiplier,
  facilities,
  medicines,
  forecasts,
  selectedFacilityId,
  selectedMedicineId,
  onSelectPair,
  onGoRecommendations,
}: Props) {
  const [pairForecast, setPairForecast] = useState<StockoutForecast | null>(null);
  const [batches, setBatches] = useState<BatchExpiry[]>([]);
  const [pairExplain, setPairExplain] = useState<PairExplanation | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const selectedMedicine = medicines.find((m) => m.id === selectedMedicineId) ?? medicines[0];
  const selectedFacility = facilities.find((f) => f.id === selectedFacilityId) ?? facilities[0];

  const medicineFacilityForecasts = useMemo(
    () =>
      forecasts
        .filter((f) => f.medicine_id === selectedMedicine?.id)
        .sort((a, b) => (a.days_to_stockout ?? 999) - (b.days_to_stockout ?? 999)),
    [forecasts, selectedMedicine],
  );

  useEffect(() => {
    if (!selectedFacility || !selectedMedicine) return;
    let cancelled = false;
    setLoading(true);
    setError(null);

    Promise.all([
      api.pairForecast(selectedFacility.id, selectedMedicine.id, dataset, demandMultiplier, 30, 30),
      api.expiryBatches(dataset, demandMultiplier, {
        facilityId: selectedFacility.id,
        medicineId: selectedMedicine.id,
      }),
      api.explainPair(selectedFacility.id, selectedMedicine.id, dataset, demandMultiplier),
    ])
      .then(([fc, bat, exp]) => {
        if (cancelled) return;
        setPairForecast(fc);
        setBatches(bat);
        setPairExplain(exp);
      })
      .catch((err: Error) => {
        if (cancelled) return;
        setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [dataset, demandMultiplier, selectedFacility?.id, selectedMedicine?.id]);

  if (!selectedMedicine || !selectedFacility) {
    return <div className="empty-box">No medicine or facility data available.</div>;
  }

  return (
    <div className="stack-lg">
      {/* Selector & Quick Facility Status Chips */}
      <div className="card">
        <div className="card-body stack-lg" style={{ gap: 12 }}>
          <div className="filter-row" style={{ justifyContent: "space-between" }}>
            <div className="filter-row">
              <div>
                <div className="control-label" style={{ marginBottom: 4 }}>Medicine</div>
                <select
                  className="select"
                  aria-label="Select medicine"
                  value={selectedMedicine.id}
                  onChange={(e) => onSelectPair(selectedFacility.id, e.target.value)}
                >
                  {medicines.map((med) => (
                    <option key={med.id} value={med.id}>
                      {med.code} — {med.name} ({med.criticality})
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <div className="control-label" style={{ marginBottom: 4 }}>Facility</div>
                <select
                  className="select"
                  aria-label="Select facility"
                  value={selectedFacility.id}
                  onChange={(e) => onSelectPair(e.target.value, selectedMedicine.id)}
                >
                  {facilities.map((fac) => (
                    <option key={fac.id} value={fac.id}>
                      {fac.code} — {fac.name}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="meta-strip">
              <span className={badgeClassForStatus(selectedMedicine.criticality)}>
                {selectedMedicine.criticality}
              </span>
              <span>Category: <strong>{selectedMedicine.category}</strong></span>
              <span>Lead time: <strong>{selectedMedicine.supplier_lead_time_days}d</strong></span>
              <span>Unit price: <strong>{formatCurrency(selectedMedicine.unit_price)}</strong>/{selectedMedicine.unit}</span>
            </div>
          </div>

          <div>
            <div className="control-label" style={{ marginBottom: 6 }}>
              Network stock posture for {selectedMedicine.code} (click to switch facility)
            </div>
            <div className="facility-chips">
              {medicineFacilityForecasts.map((row) => (
                <button
                  key={row.facility_id}
                  type="button"
                  className={`chip-btn ${row.facility_id === selectedFacility.id ? "active" : ""}`}
                  onClick={() => onSelectPair(row.facility_id, selectedMedicine.id)}
                >
                  <span
                    className="chip-dot"
                    style={{ background: DOT_COLOR[row.stock_status] ?? "#64748b" }}
                  />
                  <span>{row.facility_code}</span>
                  <span>· {row.current_stock} {row.medicine_unit}</span>
                  <span style={{ opacity: 0.8 }}>({formatDays(row.days_to_stockout)})</span>
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>

      {loading && <div className="loading-box">Loading forecast, FEFO batches, and explainability…</div>}
      {error && <div className="error-box">{error}</div>}

      {!loading && !error && pairForecast && pairExplain && (
        <>
          {/* Pair KPI Strip */}
          <div className="kpi-grid">
            <div className="kpi-card">
              <div className="kpi-header">
                <span>On-Hand Stock</span>
                <Layers size={16} color="#0f766e" />
              </div>
              <div className="kpi-value">
                {pairForecast.current_stock} {pairForecast.medicine_unit}
              </div>
              <div className="kpi-foot">
                14-day safety floor: {pairForecast.safety_stock_units} {pairForecast.medicine_unit}
              </div>
            </div>

            <div className="kpi-card">
              <div className="kpi-header">
                <span>Forecast Daily Demand</span>
                <TrendingDown size={16} color="#0369a1" />
              </div>
              <div className="kpi-value">
                {pairForecast.forecast_daily_demand.toFixed(2)} / day
              </div>
              <div className="kpi-foot">
                Model: {humanizeCode(pairForecast.model_used)} · {pairForecast.confidence} confidence
              </div>
            </div>

            <div className="kpi-card">
              <div className="kpi-header">
                <span>Days to Stockout</span>
                <CalendarClock size={16} color="#dc2626" />
              </div>
              <div className="kpi-value">{formatDays(pairForecast.days_to_stockout)}</div>
              <div className="kpi-foot">
                {pairForecast.predicted_stockout_date
                  ? `Est. ${pairForecast.predicted_stockout_date} (${formatDays(pairForecast.days_to_stockout_low)}–${formatDays(pairForecast.days_to_stockout_high)})`
                  : "Sufficient cover across horizon"}
              </div>
            </div>

            <div className="kpi-card">
              <div className="kpi-header">
                <span>Composite Risk & Waste</span>
                <AlertCircle size={16} color="#d97706" />
              </div>
              <div className="kpi-value">
                {pairExplain.risk_score.toFixed(0)}/100{" "}
                <span className={badgeClassForStatus(pairExplain.severity)} style={{ verticalAlign: "middle" }}>
                  {pairExplain.severity}
                </span>
              </div>
              <div className="kpi-foot">
                Waste exposure: {pairExplain.estimated_units_wasted} {pairExplain.medicine_unit} (
                {formatCurrency(pairExplain.estimated_value_at_risk)})
              </div>
            </div>
          </div>

          {/* Demand Forecast & Stock Trajectory Chart */}
          <div className="card">
            <div className="card-header">
              <div>
                <h2 className="card-title">
                  Demand Forecast & Depletion Trajectory — {pairForecast.facility_name}
                </h2>
                <div className="card-subtitle">
                  30-day historical consumption vs. 30-day forecast with 90% confidence band ({demandMultiplier}× demand multiplier)
                </div>
              </div>
              <span className={badgeClassForStatus(pairForecast.stock_status)}>
                {pairForecast.stock_status}
              </span>
            </div>
            <div className="card-body">
              <ForecastChart
                series={pairForecast.series}
                unit={pairForecast.medicine_unit}
                safetyStockUnits={pairForecast.safety_stock_units}
                currentStock={pairForecast.current_stock}
              />
            </div>
          </div>

          {/* Explainability & Actions */}
          <div className="card">
            <div className="card-header">
              <div>
                <h3 className="card-title">{pairExplain.headline}</h3>
                <div className="card-subtitle">Grounded operational assessment and recommended actions</div>
              </div>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => onGoRecommendations(selectedMedicine.id)}
              >
                View Plan for {selectedMedicine.code} <ArrowRight size={14} />
              </button>
            </div>
            <div className="card-body stack-lg" style={{ gap: 14 }}>
              <p style={{ margin: 0, fontSize: "0.92rem" }}>{pairExplain.summary}</p>

              <div className="factor-grid">
                {pairExplain.key_factors.map((factor) => (
                  <div key={factor.label} className="factor-box">
                    <div className="factor-label">{factor.label}</div>
                    <div className="factor-value">
                      <span className={badgeClassForStatus(factor.status)}>{factor.value}</span>
                    </div>
                    <div className="factor-detail">{factor.detail}</div>
                  </div>
                ))}
              </div>

              {pairExplain.recommended_actions.length > 0 && (
                <div>
                  <div className="control-label" style={{ marginBottom: 6 }}>Recommended Actions</div>
                  <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                    {pairExplain.recommended_actions.map((action, i) => (
                      <div key={i} style={{ display: "flex", alignItems: "center", gap: 8, fontSize: "0.86rem" }}>
                        <CheckCircle2 size={15} color="#0f766e" />
                        <span>{action}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {(pairExplain.inbound_transfers.length > 0 ||
                pairExplain.outbound_transfers.length > 0 ||
                pairExplain.procurement) && (
                <div className="meta-strip">
                  {pairExplain.inbound_transfers.map((tr) => (
                    <span key={tr.decision_index} className="badge badge-positive">
                      Inbound #{tr.decision_index}: {tr.quantity} {tr.medicine_unit} from {tr.from_facility_name}
                    </span>
                  ))}
                  {pairExplain.outbound_transfers.map((tr) => (
                    <span key={tr.decision_index} className="badge badge-info">
                      Outbound #{tr.decision_index}: {tr.quantity} {tr.medicine_unit} to {tr.to_facility_name}
                    </span>
                  ))}
                  {pairExplain.procurement && (
                    <span className="badge badge-warning">
                      Order {pairExplain.procurement.recommended_order_qty} {pairExplain.procurement.medicine_unit} by{" "}
                      {pairExplain.procurement.order_by_date}
                    </span>
                  )}
                </div>
              )}
            </div>
          </div>

          {/* FEFO Batch Breakdown */}
          <div className="card">
            <div className="card-header">
              <div>
                <h3 className="card-title">FEFO Batch Inventory ({batches.length})</h3>
                <div className="card-subtitle">
                  Batches ordered by earliest expiry date (First-Expired, First-Out consumption simulation)
                </div>
              </div>
            </div>
            <div className="table-wrap">
              {batches.length === 0 ? (
                <div className="card-body">No active batches on hand at this facility.</div>
              ) : (
                <table>
                  <thead>
                    <tr>
                      <th>Batch #</th>
                      <th>Qty</th>
                      <th>Received</th>
                      <th>Expiry Date</th>
                      <th>Days Left</th>
                      <th>Projected Used</th>
                      <th>Est. Waste</th>
                      <th>Risk</th>
                      <th>Recommendation</th>
                    </tr>
                  </thead>
                  <tbody>
                    {batches.map((b) => (
                      <tr key={b.batch_id}>
                        <td><strong>{b.batch_number}</strong></td>
                        <td>{b.quantity} {b.medicine_unit}</td>
                        <td>{b.received_date}</td>
                        <td>{b.expiry_date}</td>
                        <td>{b.days_until_expiry}d</td>
                        <td>{b.projected_units_consumed}</td>
                        <td>
                          {b.estimated_units_wasted > 0 ? (
                            <strong style={{ color: "#dc2626" }}>
                              {b.estimated_units_wasted} ({formatCurrency(b.estimated_value_at_risk)})
                            </strong>
                          ) : (
                            "0"
                          )}
                        </td>
                        <td>
                          <span className={badgeClassForStatus(b.expiry_risk)}>{b.expiry_risk}</span>
                        </td>
                        <td style={{ maxWidth: 320, fontSize: "0.8rem", color: "var(--text-secondary)" }}>
                          {b.recommendation_detail}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}
