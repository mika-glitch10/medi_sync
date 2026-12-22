import { useEffect, useState } from "react";
import { Activity, Bot, ClipboardList, Compass, LayoutDashboard, Pill, RotateCcw, Sparkles } from "lucide-react";
import { api } from "./api";
import { AssistantDrawer } from "./components/AssistantDrawer";
import { DashboardView } from "./components/DashboardView";
import { MedicineDetailView } from "./components/MedicineDetailView";
import { NetworkSimulatorView } from "./components/NetworkSimulatorView";
import { RecommendationsView } from "./components/RecommendationsView";
import type {
  ActiveTab,
  AuditLog,
  BatchExpiry,
  DatasetKey,
  DatasetSummary,
  ExpirySummary,
  Facility,
  FacilityDistance,
  Medicine,
  OptimizerPlan,
  PlanExplanation,
  StockoutForecast,
  TransferProposal,
} from "./types";

const MULTIPLIERS = [0.75, 1.0, 1.25, 1.5, 2.0];

export function App() {
  const [tab, setTab] = useState<ActiveTab>("dashboard");
  const [dataset, setDataset] = useState<DatasetKey>("demo");
  const [demandMultiplier, setDemandMultiplier] = useState<number>(1.0);
  const [backendOnline, setBackendOnline] = useState<boolean>(true);

  const [summary, setSummary] = useState<DatasetSummary | null>(null);
  const [facilities, setFacilities] = useState<Facility[]>([]);
  const [medicines, setMedicines] = useState<Medicine[]>([]);
  const [forecasts, setForecasts] = useState<StockoutForecast[]>([]);
  const [expirySummary, setExpirySummary] = useState<ExpirySummary | null>(null);
  const [atRiskBatches, setAtRiskBatches] = useState<BatchExpiry[]>([]);
  const [plan, setPlan] = useState<OptimizerPlan | null>(null);
  const [planExplanation, setPlanExplanation] = useState<PlanExplanation | null>(null);
  const [proposals, setProposals] = useState<TransferProposal[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLog[]>([]);
  const [distances, setDistances] = useState<FacilityDistance[]>([]);
  const [assistantOpen, setAssistantOpen] = useState<boolean>(false);
  const [demoMode, setDemoMode] = useState<boolean>(false);
  const [demoStep, setDemoStep] = useState<number>(1);
  const [resettingDemo, setResettingDemo] = useState<boolean>(false);
  const [refreshTick, setRefreshTick] = useState<number>(0);

  const [selectedFacilityId, setSelectedFacilityId] = useState<string>("");
  const [selectedMedicineId, setSelectedMedicineId] = useState<string>("");
  const [recMedicineFilter, setRecMedicineFilter] = useState<string>("all");

  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);

    api
      .health()
      .then(() => {
        if (!cancelled) setBackendOnline(true);
      })
      .catch(() => {
        if (!cancelled) setBackendOnline(false);
      });

    Promise.all([
      api.datasetSummary(dataset),
      api.facilities(dataset),
      api.medicines(dataset),
      api.forecasts(dataset, demandMultiplier),
      api.expirySummary(dataset, demandMultiplier),
      api.expiryBatches(dataset, demandMultiplier, { atRiskOnly: true }),
      api.optimizerPlan(dataset, demandMultiplier),
      api.explainPlan(dataset, demandMultiplier),
      api.proposals(dataset),
      api.auditLogs(dataset),
      api.distances(dataset),
    ])
      .then(([sum, facs, meds, fcs, expSum, expBatches, optPlan, expPlan, propRows, auditRows, distRows]) => {
        if (cancelled) return;
        setSummary(sum);
        setFacilities(facs);
        setMedicines(meds);
        setForecasts(fcs);
        setExpirySummary(expSum);
        setAtRiskBatches(expBatches);
        setPlan(optPlan);
        setPlanExplanation(expPlan);
        setProposals(propRows);
        setAuditLogs(auditRows);
        setDistances(distRows);
        setBackendOnline(true);

        setSelectedFacilityId((prev) =>
          facs.some((f) => f.id === prev) ? prev : (facs[0]?.id ?? ""),
        );
        setSelectedMedicineId((prev) =>
          meds.some((m) => m.id === prev) ? prev : (meds[0]?.id ?? ""),
        );
        setRecMedicineFilter((prev) =>
          prev === "all" || meds.some((m) => m.id === prev) ? prev : "all",
        );
      })
      .catch((err: Error) => {
        if (cancelled) return;
        setError(err.message);
        setBackendOnline(false);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [dataset, demandMultiplier, refreshTick]);

  const refreshWorkflow = async () => {
    const [propRows, auditRows] = await Promise.all([
      api.proposals(dataset),
      api.auditLogs(dataset),
    ]);
    setProposals(propRows);
    setAuditLogs(auditRows);
  };

  const handleSelectPair = (facilityId: string, medicineId: string) => {
    setSelectedFacilityId(facilityId);
    setSelectedMedicineId(medicineId);
    setTab("medicine");
  };

  const handleGoRecommendations = (medicineId?: string) => {
    setRecMedicineFilter(medicineId ?? "all");
    setTab("recommendations");
  };

  const handleResetDemo = async () => {
    setResettingDemo(true);
    try {
      await api.resetDemo();
      setDataset("demo");
      setDemandMultiplier(1.0);
      setRefreshTick((t) => t + 1);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setResettingDemo(false);
    }
  };

  const runDemoStep = (step: number) => {
    setDemoStep(step);
    setDataset("demo");
    if (step === 1) {
      setDemandMultiplier(1.0);
      setTab("dashboard");
    } else if (step === 2) {
      setDemandMultiplier(1.0);
      setSelectedFacilityId("fac-a");
      setSelectedMedicineId("med-x");
      setTab("medicine");
    } else if (step === 3) {
      setDemandMultiplier(1.0);
      setRecMedicineFilter("all");
      setTab("recommendations");
    } else if (step === 4) {
      setDemandMultiplier(1.5);
      setTab("simulator");
    } else if (step === 5) {
      setDemandMultiplier(1.0);
      setAssistantOpen(true);
    }
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <div className="brand-mark">
              <Activity size={20} />
            </div>
            <div>
              <div className="brand-title">MediSync AI</div>
              <div className="brand-sub">Predictive Medicine Redistribution &amp; Expiry Control</div>
            </div>
          </div>

          <nav className="nav-tabs" aria-label="Primary views">
            <button
              type="button"
              className={`nav-tab ${tab === "dashboard" ? "active" : ""}`}
              onClick={() => setTab("dashboard")}
            >
              <LayoutDashboard size={16} /> Dashboard
            </button>
            <button
              type="button"
              className={`nav-tab ${tab === "medicine" ? "active" : ""}`}
              onClick={() => setTab("medicine")}
            >
              <Pill size={16} /> Medicine Detail
            </button>
            <button
              type="button"
              className={`nav-tab ${tab === "recommendations" ? "active" : ""}`}
              onClick={() => setTab("recommendations")}
            >
              <ClipboardList size={16} /> Recommendations
              {plan && (
                <span className="badge badge-surplus">{plan.proposal_count}</span>
              )}
            </button>
            <button
              type="button"
              className={`nav-tab ${tab === "simulator" ? "active" : ""}`}
              onClick={() => setTab("simulator")}
            >
              <Compass size={16} /> Map &amp; Simulator
            </button>
          </nav>

          <div className="controls-bar">
            <div className="control-group" role="group" aria-label="Dataset selector">
              <span className="control-label">Dataset</span>
              <button
                type="button"
                className={`pill-btn ${dataset === "demo" ? "active" : ""}`}
                onClick={() => setDataset("demo")}
              >
                Demo (3×3)
              </button>
              <button
                type="button"
                className={`pill-btn ${dataset === "network" ? "active" : ""}`}
                onClick={() => setDataset("network")}
              >
                Network (12×18)
              </button>
            </div>

            <div className="control-group" role="group" aria-label="Demand surge simulator">
              <span className="control-label">Demand</span>
              {MULTIPLIERS.map((mult) => (
                <button
                  key={mult}
                  type="button"
                  className={`pill-btn ${demandMultiplier === mult ? "active" : ""}`}
                  onClick={() => setDemandMultiplier(mult)}
                >
                  {mult}×
                </button>
              ))}
            </div>

            <button
              type="button"
              className={`btn btn-sm ${demoMode ? "btn-primary" : ""}`}
              onClick={() => {
                const next = !demoMode;
                setDemoMode(next);
                if (next) runDemoStep(1);
              }}
            >
              <Sparkles size={14} /> Demo Mode
            </button>

            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => setAssistantOpen(true)}
            >
              <Bot size={15} /> Assistant
            </button>

            <span className={`status-dot ${backendOnline ? "" : "offline"}`}>
              {backendOnline ? "API Connected" : "API Offline"}
            </span>
          </div>
        </div>
      </header>

      {demoMode && (
        <div className="demo-bar" role="region" aria-label="Guided demo mode">
          <div className="demo-bar-inner">
            <div className="demo-steps">
              <strong style={{ fontSize: "0.82rem", marginRight: 6 }}>Demo Walkthrough:</strong>
              {[
                { id: 1, label: "1. Risk Matrix" },
                { id: 2, label: "2. Fac A × Med X Forecast" },
                { id: 3, label: "3. Approve & Audit" },
                { id: 4, label: "4. 1.5× Surge & Map" },
                { id: 5, label: "5. AI Assistant" },
              ].map((s) => (
                <button
                  key={s.id}
                  type="button"
                  className={`demo-step-btn ${demoStep === s.id ? "active" : ""}`}
                  onClick={() => runDemoStep(s.id)}
                >
                  {s.label}
                </button>
              ))}
            </div>

            <button
              type="button"
              className="demo-step-btn"
              disabled={resettingDemo}
              onClick={handleResetDemo}
            >
              <RotateCcw size={12} style={{ verticalAlign: "middle", marginRight: 5 }} />
              {resettingDemo ? "Resetting…" : "Reset Demo Data"}
            </button>
          </div>
        </div>
      )}

      <main className="main-content">
        {loading && (
          <div className="loading-box">
            Running demand forecasts, FEFO expiry simulation, and redistribution optimization for{" "}
            <strong>{dataset}</strong>…
          </div>
        )}

        {error && (
          <div className="error-box">
            <strong>Unable to load MediSync data:</strong> {error}. Ensure FastAPI is running on port 8000.
          </div>
        )}

        {!loading && !error && summary && expirySummary && plan && planExplanation && (
          <>
            {tab === "dashboard" && (
              <DashboardView
                summary={summary}
                facilities={facilities}
                medicines={medicines}
                forecasts={forecasts}
                expirySummary={expirySummary}
                atRiskBatches={atRiskBatches}
                plan={plan}
                planExplanation={planExplanation}
                onSelectPair={handleSelectPair}
                onGoRecommendations={() => handleGoRecommendations()}
              />
            )}

            {tab === "medicine" && (
              <MedicineDetailView
                dataset={dataset}
                demandMultiplier={demandMultiplier}
                facilities={facilities}
                medicines={medicines}
                forecasts={forecasts}
                selectedFacilityId={selectedFacilityId}
                selectedMedicineId={selectedMedicineId}
                onSelectPair={handleSelectPair}
                onGoRecommendations={handleGoRecommendations}
              />
            )}

            {tab === "recommendations" && (
              <RecommendationsView
                dataset={dataset}
                demandMultiplier={demandMultiplier}
                facilities={facilities}
                medicines={medicines}
                plan={plan}
                planExplanation={planExplanation}
                proposals={proposals}
                auditLogs={auditLogs}
                medicineFilter={recMedicineFilter}
                onMedicineFilterChange={setRecMedicineFilter}
                onInspectPair={handleSelectPair}
                onWorkflowUpdated={refreshWorkflow}
                onInventoryMutated={() => setRefreshTick((t) => t + 1)}
              />
            )}

            {tab === "simulator" && (
              <NetworkSimulatorView
                dataset={dataset}
                demandMultiplier={demandMultiplier}
                onDemandMultiplierChange={setDemandMultiplier}
                facilities={facilities}
                medicines={medicines}
                forecasts={forecasts}
                expirySummary={expirySummary}
                atRiskBatches={atRiskBatches}
                plan={plan}
                proposals={proposals}
                distances={distances}
                onSelectPair={handleSelectPair}
                onGoRecommendations={() => handleGoRecommendations()}
              />
            )}
          </>
        )}
      </main>

      <AssistantDrawer
        open={assistantOpen}
        onClose={() => setAssistantOpen(false)}
        dataset={dataset}
        demandMultiplier={demandMultiplier}
        onNavigatePair={handleSelectPair}
        onNavigateRecommendations={() => handleGoRecommendations()}
      />
    </div>
  );
}

export default App;
