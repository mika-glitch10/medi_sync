# MediSync AI

Predictive medicine redistribution, expiry risk control, and human-in-the-loop supply-chain decision support for hospitals and clinics.

## Capabilities

- **Demand Forecasting (`backend/services/forecast`)**: Holt-Winters seasonal exponential smoothing (with SES and moving-average fallbacks), 90% confidence intervals, stockout horizon estimation, and demand-surge multiplier (`0.25×`–`3.0×`).
- **FEFO Expiry & Risk Scoring (`backend/services/expiry`)**: First-Expired, First-Out batch consumption simulation, wastage projection, dollar value at risk, and composite pair risk scoring.
- **Redistribution & Procurement Optimizer (`backend/services/optimizer`)**: Constraint-enforced matching (14-day donor safety floor, arrival before stockout, arrival before expiry, recipient storage capacity) plus supplier order-by scheduling.
- **Decision Explainability & Assistant (`backend/services/explain`)**: Deterministic constraint checks, counterfactuals, alternative donor comparisons, and grounded Q&A (`POST /api/explain/ask`) with optional Gemini/OpenAI narrative polishing.
- **Approval Workflow & Audit Trail (`backend/services/proposals`)**: Persistent proposal queue (`pending` -> `approved` -> `executed` / `rejected`), quantity edits, FEFO batch inventory execution, and full `AuditLog` history.
- **Interactive Frontend (`frontend/`)**: Dashboard risk matrix, Medicine Detail forecast/FEFO view, Recommendations & Approval Queue, Geospatial Network Map + Demand Simulator, Impact Metrics, AI Assistant drawer, and Guided Demo Mode.

## Datasets

Running `python -m backend.seed` seeds two isolated datasets into SQLite (`backend/medisync.db`):
- `demo`: 3 facilities (`A`, `B`, `C`), 3 medicines (`X`, `Y`, `Z`), 90 days of demand history, acute stockouts + near-expiry surpluses.
- `network`: 12 facilities across regional hubs, 18 medicines, 132 directed transit lanes, and weekly seasonality.

## Quick Start

### 1. Backend (FastAPI)

```powershell
# From project root
backend\venv\Scripts\python.exe -m pip install -r backend\requirements.txt
backend\venv\Scripts\python.exe -m backend.seed
backend\venv\Scripts\python.exe -m uvicorn backend.main:app --reload --port 8000
```

Optional `.env` in `backend/`:
- `GEMINI_API_KEY` or `OPENAI_API_KEY` for optional LLM narrative polishing (deterministic grounded responses are used automatically when unset).

### 2. Frontend (React + Vite)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api/*` requests to `http://127.0.0.1:8000`.

## Key API Endpoints

- `GET /api/health` · `POST /api/demo/reset`
- `GET /api/datasets/{dataset}/summary` · `GET /api/facilities` · `GET /api/medicines` · `GET /api/batches` · `GET /api/distances`
- `GET /api/forecast` · `GET /api/forecast/stockouts` · `GET /api/forecast/{facility_id}/{medicine_id}`
- `GET /api/expiry` · `GET /api/expiry/summary`
- `GET /api/optimizer/plan` · `GET /api/optimizer/transfers` · `GET /api/optimizer/procurement`
- `GET /api/explain/plan` · `GET /api/explain/transfer/{decision_index}` · `GET /api/explain/pair/{facility_id}/{medicine_id}` · `POST /api/explain/ask`
- `GET /api/proposals` · `POST /api/proposals/sync` · `PATCH /api/proposals/{id}/quantity` · `POST /api/proposals/{id}/approve` · `POST /api/proposals/{id}/reject` · `POST /api/proposals/{id}/execute` · `GET /api/audit`

## Running Tests

```powershell
backend\venv\Scripts\python.exe -m pytest backend\tests -v
```

Frontend type-check & production build:

```powershell
cd frontend
npm run build
```
