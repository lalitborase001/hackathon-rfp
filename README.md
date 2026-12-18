# Agentic AI RFP Automation Platform

An Agentic AI system that automates RFP (Request for Proposal) analysis, deadline prioritization, technical OEM SKU matching, evaluation, and pricing estimation using collaborating agents.

---

## Architecture Overview

```text
Next.js Frontend (Vercel / localhost:3000)
        │
        ▼
FastAPI Backend (localhost:8000) — Main Agent Orchestrator
  ├── Sales Agent      (deadline extraction, prioritization, Groq LLM summary / fallback)
  ├── Technical Agent  (regex-aware spec extraction & OEM SKU match %)
  ├── Oumi Judge Agent (recommendation evaluation / deterministic fallback)
  └── Pricing Agent    (material + testing + total cost from pricing.csv)
        ▲
        │
Kestra Workflows (localhost:8080)
  └── Calls FastAPI endpoints, logs outputs, evaluates GO / NO-GO decisions
```

---

## Tech Stack

- **Frontend:** Next.js 16 (App Router, React 19, TypeScript, Tailwind CSS)
- **Backend:** Python 3.11+, FastAPI, Uvicorn, Pydantic
- **AI Integration:** Groq LLM (`llama-3.3-70b-versatile` via `groq` SDK; optional local parser fallback when `GROQ_API_KEY` is unset)
- **Workflow Orchestration:** Kestra (Docker Compose)
- **Code Review:** CodeRabbit
- **Deployment:** Vercel (frontend)

---

## Environment Variables

Copy `.env.example` to `.env` (or `backend/.env`) and `frontend/.env.example` to `frontend/.env.local`. Never commit real credentials.

| Variable | Location | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `GROQ_API_KEY` | Backend (`.env`) | Optional* | — | Groq API key for live LLM RFP summarization (`*`required for `backend/test_groq.py` and Kestra AI Agent flow; backend falls back to deterministic RFP text extraction when unset). |
| `GROQ_MODEL` | Backend (`.env`) | No | `llama-3.3-70b-versatile` | Groq model override. |
| `CORS_ORIGINS` | Backend (`.env`) | No | `http://localhost:3000,http://127.0.0.1:3000` | Comma-separated allowed frontend origins for CORS. |
| `NEXT_PUBLIC_API_URL` | Frontend (`.env.local` / Vercel) | No | `http://127.0.0.1:8000` | Base URL of the FastAPI backend API. |

---

## Setup & Local Execution

### 1. Backend (FastAPI)

```powershell
cd backend
python -m venv venv
.\venv\Scripts\activate      # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

Backend URLs:
- API Root: `http://127.0.0.1:8000`
- Health Check: `http://127.0.0.1:8000/health`
- Interactive Docs (Swagger): `http://127.0.0.1:8000/docs`

Available endpoints:
- `GET /` — Service metadata & endpoint list
- `GET /health` — Health status, Groq configuration & Oumi availability
- `GET /rfps` — List all RFPs in `data/rfps/` sorted by earliest due date
- `GET /sales/run[?rfp_file=rfp1.txt]` — Run Sales Agent
- `GET /technical/run[?rfp_file=rfp1.txt]` — Run Technical Agent
- `GET /pricing/run[?rfp_file=rfp1.txt]` — Run Technical + Pricing Agents
- `GET /rfp/full-run[?rfp_file=rfp1.txt]` — Run full orchestrated workflow

### 2. Frontend (Next.js)

```powershell
cd frontend
npm install
npm run dev
```

Frontend runs at: `http://localhost:3000`

### 3. Kestra Workflow Orchestration (Optional)

Requires Docker Desktop running locally:

```powershell
docker compose -f kestra/docker-compose.yml up -d
```

Open Kestra UI at `http://localhost:8080`, then create/import flows from `kestra/flows/`:
- `rfp_kestra_orchestration.yml` — Calls `/rfp/full-run`, logs key metrics, evaluates GO/NO-GO budget threshold
- `rfp_summarize_and_decide.yml` — Calls `/rfp/full-run` and runs a Groq-backed AI Agent (requires `GROQ_API_KEY` secret in Kestra)
- `sales_agent.yaml`, `technical_agent.yaml`, `pricing_agent.yaml`, `main_agent.yaml` — Individual agent flows
- `hello_world.yaml` — Smoke test flow

### 4. Running Tests

```powershell
cd backend
.\venv\Scripts\pip install -r requirements-dev.txt
.\venv\Scripts\pytest -v
```

To test live Groq connectivity (requires `GROQ_API_KEY`):

```powershell
cd backend
.\venv\Scripts\python test_groq.py
```

Frontend checks:

```powershell
cd frontend
npx tsc --noEmit
npm run lint
npm run build
```

---

## Sample / Dummy Data Notice

The files in `data/rfps/*.txt`, `data/sku/sku.csv`, and `data/pricing/pricing.csv` are synthetic sample datasets created for demonstration. The API and UI explicitly flag these as sample/dummy data, and mark whether Sales summarization used Groq LLM or local parser fallback, and whether evaluation used Oumi or deterministic fallback.

---

## Vercel Deployment Notes

- Import the repository in Vercel and set **Root Directory** to `frontend`.
- Add environment variable `NEXT_PUBLIC_API_URL` pointing to your deployed FastAPI backend URL.
- Update `CORS_ORIGINS` on the backend to include your Vercel domain (e.g. `https://your-app.vercel.app`).
