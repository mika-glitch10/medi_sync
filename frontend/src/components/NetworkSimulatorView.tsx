import { useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  Compass,
  Gauge,
  MapPin,
  PackageCheck,
  ShieldCheck,
  TrendingUp,
} from "lucide-react";
import { api } from "../api";
import type {
  BatchExpiry,
  DatasetKey,
  ExpirySummary,
  Facility,
  FacilityDistance,
  Medicine,
  OptimizerPlan,
  StockoutForecast,
  TransferProposal,
} from "../types";
import { badgeClassForStatus, formatCurrency, formatDays } from "../utils";

interface Props {
  dataset: DatasetKey;
  demandMultiplier: number;
  onDemandMultiplierChange: (val: number) => void;
  facilities: Facility[];
  medicines: Medicine[];
  forecasts: StockoutForecast[];
  expirySummary: ExpirySummary;
  atRiskBatches: BatchExpiry[];
  plan: OptimizerPlan;
  proposals: TransferProposal[];
  distances: FacilityDistance[];
  onSelectPair: (facilityId: string, medicineId: string) => void;
  onGoRecommendations: () => void;
}

const SCENARIOS = [
  { label: "Quiet (0.75×)", mult: 0.75 },
  { label: "Baseline (1.0×)", mult: 1.0 },
  { label: "Seasonal Flu (1.25×)", mult: 1.25 },
  { label: "Outbreak Surge (1.5×)", mult: 1.5 },
  { label: "Emergency Spike (2.0×)", mult: 2.0 },
];

const SEV_COLOR: Record<string, string> = {
  critical: "#dc2626",
  high: "#d97706",
  medium: "#0369a1",
  low: "#0f766e",
};

export function NetworkSimulatorView({
  dataset,
  demandMultiplier,
  onDemandMultiplierChange,
  facilities,
  medicines,
  forecasts,
  expirySummary,
  atRiskBatches,
  plan,
  proposals: queuedProposals,
  distances,
  onSelectPair,
  onGoRecommendations,
}: Props) {
  const [selectedFacilityId, setSelectedFacilityId] = useState<string>(
    facilities[0]?.id ?? "",
  );
  const [baselinePlan, setBaselinePlan] = useState<OptimizerPlan | null>(null);
  const [baselineForecasts, setBaselineForecasts] = useState<StockoutForecast[] | null>(null);

  useEffect(() => {
    if (!facilities.some((f) => f.id === selectedFacilityId)) {
      setSelectedFacilityId(facilities[0]?.id ?? "");
    }
  }, [facilities, selectedFacilityId]);

  useEffect(() => {
    let cancelled = false;
    if (demandMultiplier === 1.0) {
      setBaselinePlan(plan);
      setBaselineForecasts(forecasts);
      return;
    }
    Promise.all([
      api.optimizerPlan(dataset, 1.0),
      api.forecasts(dataset, 1.0),
    ])
      .then(([bPlan, bFc]) => {
        if (cancelled) return;
        setBaselinePlan(bPlan);
        setBaselineForecasts(bFc);
      })
      .catch(() => {
        // Keep current view functional if baseline fetch fails
      });
    return () => {
      cancelled = true;
    };
  }, [dataset, demandMultiplier, plan, forecasts]);

  const medicineMap = useMemo(
    () => new Map(medicines.map((m) => [m.id, m])),
    [medicines],
  );
  const facilityMap = useMemo(
    () => new Map(facilities.map((f) => [f.id, f])),
    [facilities],
  );

  // Impact Metrics computation
  const impact = useMemo(() => {
    const batchMap = new Map(atRiskBatches.map((b) => [b.batch_id, b]));
    const batchRemainingWaste = new Map<string, number>();
    for (const b of atRiskBatches) {
      batchRemainingWaste.set(b.batch_id, b.estimated_units_wasted);
    }

    let unitsSavedFromExpiry = 0;
    let valueSavedFromExpiry = 0;
    const rescuedPairKeys = new Set<string>();
    const recipientPostStock = new Map<string, number>();
    for (const f of forecasts) {
      recipientPostStock.set(`${f.facility_id}::${f.medicine_id}`, f.current_stock);
    }

    for (const tr of plan.proposals) {
      const rKey = `${tr.to_facility_id}::${tr.medicine_id}`;
      recipientPostStock.set(rKey, (recipientPostStock.get(rKey) ?? tr.recipient_stock_before) + tr.quantity);
      if (tr.recipient_stock_before < tr.recipient_safety_stock) {
        rescuedPairKeys.add(rKey);
      }

      if (tr.batch_id && batchMap.has(tr.batch_id)) {
        const remWaste = batchRemainingWaste.get(tr.batch_id) ?? 0;
        const saved = Math.min(tr.quantity, remWaste);
        if (saved > 0) {
          batchRemainingWaste.set(tr.batch_id, remWaste - saved);
          unitsSavedFromExpiry += saved;
          const unitPrice = medicineMap.get(tr.medicine_id)?.unit_price ?? 0;
          valueSavedFromExpiry += saved * unitPrice;
        }
      }
    }

    // Also update donor reductions for safety-floor coverage rate
    const netStockAfter = new Map(recipientPostStock);
    for (const tr of plan.proposals) {
      const dKey = `${tr.from_facility_id}::${tr.medicine_id}`;
      netStockAfter.set(dKey, Math.max(0, (netStockAfter.get(dKey) ?? tr.donor_stock_before) - tr.quantity));
    }

    const totalPairs = Math.max(1, forecasts.length);
    const safeBefore = forecasts.filter((f) => f.current_stock >= f.safety_stock_units).length;
    const safeAfter = forecasts.filter((f) => {
      const after = netStockAfter.get(`${f.facility_id}::${f.medicine_id}`) ?? f.current_stock;
      return after >= f.safety_stock_units;
    }).length;

    const totalUnitsRedistributed = plan.proposals.reduce((s, p) => s + p.quantity, 0);
    const redistributionValue = plan.proposals.reduce(
      (s, p) => s + p.quantity * (medicineMap.get(p.medicine_id)?.unit_price ?? 0),
      0,
    );
    const procurementSpend = plan.procurement.reduce((s, p) => s + p.estimated_cost, 0);
    const executedUnits = queuedProposals
      .filter((p) => p.status === "executed")
      .reduce((s, p) => s + p.quantity, 0);
    const approvedUnits = queuedProposals
      .filter((p) => p.status === "approved")
      .reduce((s, p) => s + p.quantity, 0);

    const critNow = forecasts.filter((f) => f.stock_status === "critical").length;
    const critBaseline = baselineForecasts
      ? baselineForecasts.filter((f) => f.stock_status === "critical").length
      : critNow;

    return {
      rescuedPairs: rescuedPairKeys.size,
      unitsSavedFromExpiry,
      valueSavedFromExpiry,
      safeBeforePct: Math.round((safeBefore / totalPairs) * 100),
      safeAfterPct: Math.round((safeAfter / totalPairs) * 100),
      totalUnitsRedistributed,
      redistributionValue,
      procurementSpend,
      executedUnits,
      approvedUnits,
      critNow,
      critDelta: critNow - critBaseline,
      baseProposals: baselinePlan?.proposal_count ?? plan.proposal_count,
      baseProcurement: baselinePlan?.procurement_count ?? plan.procurement_count,
    };
  }, [forecasts, atRiskBatches, plan, queuedProposals, medicineMap, baselineForecasts, baselinePlan]);

  // Geospatial projection for SVG Map
  const mapData = useMemo(() => {
    const width = 760;
    const height = 430;
    const padX = 72;
    const padY = 58;

    const lats = facilities.map((f) => f.lat);
    const lngs = facilities.map((f) => f.lng);
    const minLat = Math.min(...lats);
    const maxLat = Math.max(...lats);
    const minLng = Math.min(...lngs);
    const maxLng = Math.max(...lngs);
    const spanLat = Math.max(0.01, maxLat - minLat);
    const spanLng = Math.max(0.01, maxLng - minLng);

    const project = (lat: number, lng: number) => ({
      x: padX + ((lng - minLng) / spanLng) * (width - padX * 2),
      y: height - padY - ((lat - minLat) / spanLat) * (height - padY * 2),
    });

    const facStock = new Map<string, number>();
    for (const f of forecasts) {
      facStock.set(f.facility_id, (facStock.get(f.facility_id) ?? 0) + f.current_stock);
    }

    const worstSev = new Map<string, string>();
    const sevOrder: Record<string, number> = { critical: 0, high: 1, medium: 2, low: 3 };
    for (const pair of expirySummary.pair_risk_scores) {
      const prev = worstSev.get(pair.facility_id);
      if (!prev || sevOrder[pair.severity] < sevOrder[prev]) {
        worstSev.set(pair.facility_id, pair.severity);
      }
    }

    const nodes = facilities.map((fac) => {
      const pos = project(fac.lat, fac.lng);
      return {
        ...fac,
        ...pos,
        stockUsed: facStock.get(fac.id) ?? 0,
        severity: worstSev.get(fac.id) ?? "low",
      };
    });
    const nodeMap = new Map(nodes.map((n) => [n.id, n]));

    // Deduplicated corridor lines
    const seenLane = new Set<string>();
    const lanes: Array<{ x1: number; y1: number; x2: number; y2: number; key: string }> = [];
    for (const d of distances) {
      const key = [d.from_facility_id, d.to_facility_id].sort().join("::");
      if (seenLane.has(key)) continue;
      seenLane.add(key);
      const a = nodeMap.get(d.from_facility_id);
      const b = nodeMap.get(d.to_facility_id);
      if (a && b) {
        lanes.push({ key, x1: a.x, y1: a.y, x2: b.x, y2: b.y });
      }
    }

    // Aggregate proposed transfers by directed pair
    const arcBuckets = new Map<
      string,
      { from: string; to: string; units: number; count: number; executed: boolean }
    >();
    for (const tr of plan.proposals) {
      const key = `${tr.from_facility_id}->${tr.to_facility_id}`;
      const cur = arcBuckets.get(key) ?? {
        from: tr.from_facility_id,
        to: tr.to_facility_id,
        units: 0,
        count: 0,
        executed: false,
      };
      cur.units += tr.quantity;
      cur.count += 1;
      arcBuckets.set(key, cur);
    }
    for (const prop of queuedProposals) {
      if (prop.status !== "executed") continue;
      const key = `${prop.from_facility_id}->${prop.to_facility_id}`;
      const cur = arcBuckets.get(key) ?? {
        from: prop.from_facility_id,
        to: prop.to_facility_id,
        units: 0,
        count: 0,
        executed: true,
      };
      cur.executed = true;
      if (cur.count === 0) {
        cur.units += prop.quantity;
        cur.count += 1;
      }
      arcBuckets.set(key, cur);
    }

    const arcs = Array.from(arcBuckets.values())
      .map((arc) => {
        const a = nodeMap.get(arc.from);
        const b = nodeMap.get(arc.to);
        if (!a || !b) return null;
        const dx = b.x - a.x;
        const dy = b.y - a.y;
        const len = Math.max(1, Math.hypot(dx, dy));
        const nx = -dy / len;
        const ny = dx / len;
        const curve = Math.min(36, len * 0.18);
        const cx = (a.x + b.x) / 2 + nx * curve;
        const cy = (a.y + b.y) / 2 + ny * curve;
        const lx = 0.25 * a.x + 0.5 * cx + 0.25 * b.x;
        const ly = 0.25 * a.y + 0.5 * cy + 0.25 * b.y;
        return {
          ...arc,
          d: `M ${a.x.toFixed(1)} ${a.y.toFixed(1)} Q ${cx.toFixed(1)} ${cy.toFixed(1)} ${b.x.toFixed(1)} ${b.y.toFixed(1)}`,
          lx,
          ly,
        };
      })
      .filter((x): x is NonNullable<typeof x> => x !== null);

    return { width, height, nodes, lanes, arcs };
  }, [facilities, forecasts, expirySummary, distances, plan.proposals, queuedProposals]);

  const selectedFacility = facilityMap.get(selectedFacilityId) ?? facilities[0];
  const selectedFacilityPairs = useMemo(
    () =>
      forecasts
        .filter((f) => f.facility_id === selectedFacility?.id)
        .sort((a, b) => (a.days_to_stockout ?? 999) - (b.days_to_stockout ?? 999)),
    [forecasts, selectedFacility],
  );
  const selectedFacilityInbound = plan.proposals.filter(
    (p) => p.to_facility_id === selectedFacility?.id,
  );
  const selectedFacilityOutbound = plan.proposals.filter(
    (p) => p.from_facility_id === selectedFacility?.id,
  );

  return (
    <div className="stack-lg">
      {/* What-If Demand Surge Simulator */}
      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">
              <Gauge size={18} color="#0f766e" /> What-If Demand Surge Simulator
            </h2>
            <div className="card-subtitle">
              Stress-test daily consumption from 0.25× to 3.0× and inspect live stockout, expiry, and transfer shifts vs. baseline (1.0×).
            </div>
          </div>

          <div className="filter-row">
            <input
              type="range"
              min={0.25}
              max={3.0}
              step={0.05}
              value={demandMultiplier}
              onChange={(e) => onDemandMultiplierChange(Number(e.target.value))}
              className="sim-slider"
              aria-label="Demand surge multiplier slider"
            />
            <span className="badge badge-surplus" style={{ fontSize: "0.86rem", padding: "5px 11px" }}>
              {demandMultiplier.toFixed(2)}× demand
            </span>
          </div>
        </div>

        <div className="card-body stack-lg" style={{ gap: 12 }}>
          <div className="subtabs">
            {SCENARIOS.map((sc) => (
              <button
                key={sc.label}
                type="button"
                className={`subtab ${Math.abs(demandMultiplier - sc.mult) < 0.01 ? "active" : ""}`}
                onClick={() => onDemandMultiplierChange(sc.mult)}
              >
                {sc.label}
              </button>
            ))}
          </div>

          <div className="meta-strip">
            <span>
              Critical pairs (&le;7d): <strong>{impact.critNow}</strong>{" "}
              {demandMultiplier !== 1.0 && (
                <span style={{ color: impact.critDelta > 0 ? "var(--critical)" : "var(--success)" }}>
                  ({impact.critDelta >= 0 ? `+${impact.critDelta}` : impact.critDelta} vs 1.0×)
                </span>
              )}
            </span>
            <span>
              Transfers needed: <strong>{plan.proposal_count}</strong>{" "}
              {demandMultiplier !== 1.0 && `(baseline: ${impact.baseProposals})`}
            </span>
            <span>
              External supplier orders: <strong>{plan.procurement_count}</strong>{" "}
              {demandMultiplier !== 1.0 && `(baseline: ${impact.baseProcurement})`}
            </span>
            <span>
              Expiry waste exposure: <strong>{expirySummary.total_units_at_risk} units</strong> (
              {formatCurrency(expirySummary.total_value_at_risk)})
            </span>
          </div>
        </div>
      </div>

      {/* Impact Metrics Strip */}
      <div className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-header">
            <span>Expiry Waste Prevented</span>
            <PackageCheck size={16} color="#0f766e" />
          </div>
          <div className="kpi-value">{impact.unitsSavedFromExpiry.toLocaleString()} units</div>
          <div className="kpi-foot">
            {formatCurrency(impact.valueSavedFromExpiry)} near-expiry stock rescued via FEFO transfers
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-header">
            <span>Safety-Floor Coverage</span>
            <ShieldCheck size={16} color="#0369a1" />
          </div>
          <div className="kpi-value">
            {impact.safeBeforePct}% → {impact.safeAfterPct}%
          </div>
          <div className="kpi-foot">
            {impact.rescuedPairs} deficit pair(s) reinforced by {impact.totalUnitsRedistributed} moved units
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-header">
            <span>Internal Redistribution Value</span>
            <TrendingUp size={16} color="#15803d" />
          </div>
          <div className="kpi-value">{formatCurrency(impact.redistributionValue)}</div>
          <div className="kpi-foot">
            vs. {formatCurrency(impact.procurementSpend)} external replenishment required
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-header">
            <span>Dispatch Execution</span>
            <Compass size={16} color="#d97706" />
          </div>
          <div className="kpi-value">{impact.executedUnits.toLocaleString()} units</div>
          <div className="kpi-foot">
            Executed on ledger · {impact.approvedUnits} approved awaiting dispatch
          </div>
        </div>
      </div>

      {/* Geospatial Network Map & Facility Inspector */}
      <div className="card">
        <div className="card-header">
          <div>
            <h2 className="card-title">
              <MapPin size={17} color="#0f766e" /> Regional Facility &amp; Redistribution Map
            </h2>
            <div className="card-subtitle">
              Projected from facility coordinates ({dataset}). Click any node to inspect inventory and transfer lanes.
            </div>
          </div>

          <div className="meta-strip">
            <span className="badge badge-critical">Critical facility</span>
            <span className="badge badge-high">High risk</span>
            <span className="badge badge-healthy">Healthy / Surplus</span>
            <button type="button" className="btn btn-sm" onClick={onGoRecommendations}>
              Open Approval Queue <ArrowRight size={14} />
            </button>
          </div>
        </div>

        <div className="card-body">
          <div className="map-layout">
            <div className="map-canvas">
              <svg
                viewBox={`0 0 ${mapData.width} ${mapData.height}`}
                style={{ width: "100%", height: "auto", display: "block" }}
              >
                <defs>
                  <marker
                    id="arrow-teal"
                    viewBox="0 0 10 10"
                    refX="8"
                    refY="5"
                    markerWidth="6"
                    markerHeight="6"
                    orient="auto-start-reverse"
                  >
                    <path d="M 0 1 L 10 5 L 0 9 z" fill="#0f766e" />
                  </marker>
                  <marker
                    id="arrow-green"
                    viewBox="0 0 10 10"
                    refX="8"
                    refY="5"
                    markerWidth="6"
                    markerHeight="6"
                    orient="auto-start-reverse"
                  >
                    <path d="M 0 1 L 10 5 L 0 9 z" fill="#15803d" />
                  </marker>
                </defs>

                {/* Base courier lanes */}
                {mapData.lanes.map((lane) => (
                  <line
                    key={lane.key}
                    x1={lane.x1}
                    y1={lane.y1}
                    x2={lane.x2}
                    y2={lane.y2}
                    stroke="#cbd5e1"
                    strokeWidth="1"
                    opacity="0.55"
                  />
                ))}

                {/* Active transfer arcs */}
                {mapData.arcs.map((arc) => {
                  const highlighted =
                    arc.from === selectedFacility?.id || arc.to === selectedFacility?.id;
                  return (
                    <g key={`${arc.from}-${arc.to}`}>
                      <path
                        d={arc.d}
                        fill="none"
                        stroke={arc.executed ? "#15803d" : "#0f766e"}
                        strokeWidth={highlighted ? 2.8 : 1.8}
                        strokeDasharray={arc.executed ? undefined : "6 4"}
                        markerEnd={arc.executed ? "url(#arrow-green)" : "url(#arrow-teal)"}
                        opacity={highlighted || !selectedFacility ? 0.95 : 0.45}
                      />
                      <rect
                        x={arc.lx - 20}
                        y={arc.ly - 10}
                        width="40"
                        height="18"
                        rx="9"
                        fill="#ffffff"
                        stroke={arc.executed ? "#15803d" : "#0f766e"}
                        strokeWidth="1"
                      />
                      <text
                        x={arc.lx}
                        y={arc.ly + 3}
                        textAnchor="middle"
                        fontSize="10"
                        fontWeight="700"
                        fill={arc.executed ? "#15803d" : "#0f766e"}
                      >
                        {arc.units}u
                      </text>
                    </g>
                  );
                })}

                {/* Facility nodes */}
                {mapData.nodes.map((node) => {
                  const isSelected = node.id === selectedFacility?.id;
                  const radius = Math.max(13, Math.min(22, 10 + Math.sqrt(node.storage_capacity) * 0.24));
                  const fill = SEV_COLOR[node.severity] ?? "#0f766e";
                  return (
                    <g
                      key={node.id}
                      style={{ cursor: "pointer" }}
                      onClick={() => setSelectedFacilityId(node.id)}
                    >
                      {isSelected && (
                        <circle
                          cx={node.x}
                          cy={node.y}
                          r={radius + 6}
                          fill="none"
                          stroke="#0f172a"
                          strokeWidth="2"
                          strokeDasharray="3 3"
                        />
                      )}
                      <circle
                        cx={node.x}
                        cy={node.y}
                        r={radius}
                        fill={fill}
                        stroke="#ffffff"
                        strokeWidth="2.5"
                      />
                      <text
                        x={node.x}
                        y={node.y + 4}
                        textAnchor="middle"
                        fontSize="11"
                        fontWeight="700"
                        fill="#ffffff"
                      >
                        {node.code}
                      </text>
                      <text
                        x={node.x}
                        y={node.y + radius + 14}
                        textAnchor="middle"
                        fontSize="10.5"
                        fontWeight="600"
                        fill="#1e293b"
                      >
                        {node.name.split(" (")[0]}
                      </text>
                    </g>
                  );
                })}
              </svg>
            </div>

            {/* Facility Side Inspector */}
            {selectedFacility && (
              <div className="stack-lg" style={{ gap: 12 }}>
                <div className="stock-box">
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                    <strong style={{ fontSize: "0.95rem" }}>{selectedFacility.name}</strong>
                    <span className="badge badge-muted">{selectedFacility.type}</span>
                  </div>
                  <div className="meta-strip" style={{ marginTop: 6 }}>
                    <span>Region: <strong>{selectedFacility.region}</strong></span>
                    <span>Capacity: <strong>{selectedFacility.storage_capacity}</strong></span>
                    <span>
                      Stock:{" "}
                      <strong>
                        {selectedFacilityPairs.reduce((s, r) => s + r.current_stock, 0)}
                      </strong>
                    </span>
                  </div>
                </div>

                <div className="stock-box">
                  <div className="control-label" style={{ marginBottom: 6 }}>
                    Planned Lanes ({selectedFacilityInbound.length} in · {selectedFacilityOutbound.length} out)
                  </div>
                  {selectedFacilityInbound.length === 0 && selectedFacilityOutbound.length === 0 ? (
                    <div style={{ fontSize: "0.81rem", color: "var(--text-muted)" }}>
                      No transfers routed through this facility under current multiplier.
                    </div>
                  ) : (
                    <div style={{ display: "flex", flexDirection: "column", gap: 5, fontSize: "0.81rem" }}>
                      {selectedFacilityInbound.map((tr) => (
                        <div key={`in-${tr.decision_index}`}>
                          <span className="badge badge-positive">IN</span>{" "}
                          <strong>{tr.quantity} {tr.medicine_unit}</strong> {tr.medicine_code} from{" "}
                          <strong>{tr.from_facility_code}</strong> ({tr.transit_days?.toFixed(2)}d)
                        </div>
                      ))}
                      {selectedFacilityOutbound.map((tr) => (
                        <div key={`out-${tr.decision_index}`}>
                          <span className="badge badge-info">OUT</span>{" "}
                          <strong>{tr.quantity} {tr.medicine_unit}</strong> {tr.medicine_code} to{" "}
                          <strong>{tr.to_facility_code}</strong> ({tr.transit_days?.toFixed(2)}d)
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div className="card">
                  <div className="card-header" style={{ padding: "10px 12px" }}>
                    <strong style={{ fontSize: "0.84rem" }}>Urgent Stock at {selectedFacility.code}</strong>
                  </div>
                  <div className="table-wrap">
                    <table>
                      <thead>
                        <tr>
                          <th>Medicine</th>
                          <th>Stock</th>
                          <th>Cover</th>
                          <th>Status</th>
                        </tr>
                      </thead>
                      <tbody>
                        {selectedFacilityPairs.slice(0, 6).map((row) => (
                          <tr
                            key={row.medicine_id}
                            className="clickable-row"
                            onClick={() => onSelectPair(row.facility_id, row.medicine_id)}
                          >
                            <td><strong>{row.medicine_code}</strong></td>
                            <td>{row.current_stock}</td>
                            <td>{formatDays(row.days_to_stockout)}</td>
                            <td>
                              <span className={badgeClassForStatus(row.stock_status)}>
                                {row.stock_status}
                              </span>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
