import { useMemo, useState } from "react";
import type { ForecastPoint } from "../types";

interface Props {
  series: ForecastPoint[];
  unit: string;
  safetyStockUnits: number;
  currentStock: number;
}

export function ForecastChart({ series, unit, safetyStockUnits, currentStock }: Props) {
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);
  const [showStockOverlay, setShowStockOverlay] = useState(true);

  const dims = { width: 820, height: 290, top: 20, right: 56, bottom: 34, left: 48 };
  const plotW = dims.width - dims.left - dims.right;
  const plotH = dims.height - dims.top - dims.bottom;

  const { maxDemand, maxStock, bandPath, actualPath, predPath, stockPath, splitX } = useMemo(() => {
    if (series.length === 0) {
      return {
        maxDemand: 10,
        maxStock: 10,
        bandPath: "",
        actualPath: "",
        predPath: "",
        stockPath: "",
        splitX: dims.left,
      };
    }

    const demandVals: number[] = [];
    const stockVals: number[] = [currentStock, safetyStockUnits];
    for (const pt of series) {
      if (pt.actual !== null) demandVals.push(pt.actual);
      if (pt.predicted !== null) demandVals.push(pt.predicted);
      if (pt.upper !== null) demandVals.push(pt.upper);
      if (pt.projected_stock !== null) stockVals.push(pt.projected_stock);
    }

    const dMax = Math.max(2, ...demandVals) * 1.15;
    const sMax = Math.max(5, ...stockVals) * 1.1;

    const xFor = (i: number) =>
      dims.left + (series.length <= 1 ? 0 : (i / (series.length - 1)) * plotW);
    const yDemand = (v: number) => dims.top + plotH - (v / dMax) * plotH;
    const yStock = (v: number) => dims.top + plotH - (v / sMax) * plotH;

    const actualPts: string[] = [];
    const predPts: string[] = [];
    const stockPts: string[] = [];
    const upperPts: string[] = [];
    const lowerPts: string[] = [];
    let firstPredIdx = -1;

    series.forEach((pt, idx) => {
      const x = xFor(idx);
      if (pt.actual !== null) {
        actualPts.push(`${actualPts.length === 0 ? "M" : "L"}${x.toFixed(1)},${yDemand(pt.actual).toFixed(1)}`);
      }
      if (pt.predicted !== null) {
        if (firstPredIdx === -1) firstPredIdx = idx;
        predPts.push(`${predPts.length === 0 ? "M" : "L"}${x.toFixed(1)},${yDemand(pt.predicted).toFixed(1)}`);
        if (pt.upper !== null && pt.lower !== null) {
          upperPts.push(`${x.toFixed(1)},${yDemand(pt.upper).toFixed(1)}`);
          lowerPts.unshift(`${x.toFixed(1)},${yDemand(pt.lower).toFixed(1)}`);
        }
      }
      if (pt.projected_stock !== null) {
        stockPts.push(`${stockPts.length === 0 ? "M" : "L"}${x.toFixed(1)},${yStock(pt.projected_stock).toFixed(1)}`);
      }
    });

    const band =
      upperPts.length > 1
        ? `M${upperPts.join(" L")} L${lowerPts.join(" L")} Z`
        : "";

    return {
      maxDemand: dMax,
      maxStock: sMax,
      bandPath: band,
      actualPath: actualPts.join(" "),
      predPath: predPts.join(" "),
      stockPath: stockPts.join(" "),
      splitX: firstPredIdx >= 0 ? xFor(firstPredIdx) : dims.left,
    };
  }, [series, currentStock, safetyStockUnits, plotH, plotW, dims.left, dims.top]);

  if (series.length === 0) {
    return <div className="empty-box">No consumption time series available for this pair.</div>;
  }

  const xFor = (i: number) =>
    dims.left + (series.length <= 1 ? 0 : (i / (series.length - 1)) * plotW);
  const safetyY = dims.top + plotH - (safetyStockUnits / maxStock) * plotH;
  const activePoint = hoverIdx !== null ? series[hoverIdx] : null;

  const yTicks = [0, 0.25, 0.5, 0.75, 1];
  const xTickIndices = [
    0,
    Math.floor((series.length - 1) * 0.33),
    Math.floor((series.length - 1) * 0.66),
    series.length - 1,
  ];

  return (
    <div className="stack-lg" style={{ gap: 10 }}>
      <div className="filter-row" style={{ justifyContent: "space-between" }}>
        <div className="meta-strip">
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <span style={{ width: 14, height: 3, background: "#0369a1", display: "inline-block" }} />
            Actual demand
          </span>
          <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            <span style={{ width: 14, height: 0, borderTop: "2.5px dashed #0f766e", display: "inline-block" }} />
            Forecast (90% band)
          </span>
          {showStockOverlay && (
            <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
              <span style={{ width: 14, height: 3, background: "#d97706", display: "inline-block" }} />
              Projected stock ({unit})
            </span>
          )}
        </div>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => setShowStockOverlay((v) => !v)}
        >
          {showStockOverlay ? "Hide Stock Curve" : "Show Stock Curve"}
        </button>
      </div>

      <div className="chart-wrap">
        <svg
          viewBox={`0 0 ${dims.width} ${dims.height}`}
          style={{ width: "100%", height: "auto", display: "block" }}
          onMouseLeave={() => setHoverIdx(null)}
        >
          {yTicks.map((t) => {
            const y = dims.top + plotH - t * plotH;
            const dLabel = (maxDemand * t).toFixed(1);
            const sLabel = Math.round(maxStock * t);
            return (
              <g key={t}>
                <line x1={dims.left} y1={y} x2={dims.left + plotW} y2={y} stroke="#e2e8f0" strokeWidth="1" />
                <text x={dims.left - 8} y={y + 4} textAnchor="end" fontSize="11" fill="#64748b">
                  {dLabel}
                </text>
                {showStockOverlay && (
                  <text x={dims.left + plotW + 8} y={y + 4} textAnchor="start" fontSize="11" fill="#b45309">
                    {sLabel}
                  </text>
                )}
              </g>
            );
          })}

          {/* Forecast start divider */}
          <line
            x1={splitX}
            y1={dims.top}
            x2={splitX}
            y2={dims.top + plotH}
            stroke="#94a3b8"
            strokeDasharray="4 4"
            strokeWidth="1"
          />

          {/* Safety stock reference */}
          {showStockOverlay && safetyStockUnits <= maxStock && (
            <g>
              <line
                x1={splitX}
                y1={safetyY}
                x2={dims.left + plotW}
                y2={safetyY}
                stroke="#dc2626"
                strokeDasharray="3 3"
                strokeWidth="1.2"
                opacity="0.65"
              />
              <text
                x={dims.left + plotW - 4}
                y={safetyY - 5}
                textAnchor="end"
                fontSize="10"
                fill="#dc2626"
              >
                Safety floor ({safetyStockUnits})
              </text>
            </g>
          )}

          {bandPath && <path d={bandPath} fill="#0f766e" opacity="0.14" />}
          {actualPath && <path d={actualPath} fill="none" stroke="#0369a1" strokeWidth="2.2" />}
          {predPath && (
            <path d={predPath} fill="none" stroke="#0f766e" strokeWidth="2.4" strokeDasharray="6 4" />
          )}
          {showStockOverlay && stockPath && (
            <path d={stockPath} fill="none" stroke="#d97706" strokeWidth="2.2" />
          )}

          {/* X-axis ticks */}
          {xTickIndices.map((idx) => (
            <text
              key={idx}
              x={xFor(idx)}
              y={dims.top + plotH + 20}
              textAnchor="middle"
              fontSize="11"
              fill="#64748b"
            >
              {series[idx]?.date.slice(5)}
            </text>
          ))}

          {/* Hover vertical guide */}
          {hoverIdx !== null && (
            <line
              x1={xFor(hoverIdx)}
              y1={dims.top}
              x2={xFor(hoverIdx)}
              y2={dims.top + plotH}
              stroke="#0f172a"
              strokeWidth="1"
              opacity="0.35"
            />
          )}

          {/* Invisible hover columns */}
          {series.map((pt, idx) => {
            const colW = plotW / Math.max(1, series.length);
            return (
              <rect
                key={pt.date}
                x={xFor(idx) - colW / 2}
                y={dims.top}
                width={colW}
                height={plotH}
                fill="transparent"
                onMouseEnter={() => setHoverIdx(idx)}
              />
            );
          })}
        </svg>

        {activePoint && (
          <div className="chart-tooltip">
            <div style={{ fontWeight: 700, marginBottom: 4 }}>{activePoint.date}</div>
            {activePoint.actual !== null && (
              <div>Actual burn: {activePoint.actual.toFixed(1)} {unit}/day</div>
            )}
            {activePoint.predicted !== null && (
              <div>
                Forecast: {activePoint.predicted.toFixed(1)} {unit}/day
                {activePoint.lower !== null && activePoint.upper !== null
                  ? ` (${activePoint.lower.toFixed(1)}–${activePoint.upper.toFixed(1)})`
                  : ""}
              </div>
            )}
            {activePoint.projected_stock !== null && (
              <div>Projected stock: {activePoint.projected_stock.toFixed(1)} {unit}</div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
