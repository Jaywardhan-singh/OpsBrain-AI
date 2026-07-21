# OpsBrain AI

**Autonomous Knowledge Intelligence Platform for Industrial Assets & Operations**

OpsBrain AI ingests heterogeneous industrial documents (OEM manuals, maintenance work orders, inspection reports, regulatory extracts), constructs a unified **Asset Knowledge Graph**, and exposes a **Field Engineer Expert Copilot** with hybrid Graph-RAG answers, RCA predictions, and compliance flags.

## Architecture

| Layer | Stack |
|-------|--------|
| LLM (extraction / RCA) | Google Gemini (`google-genai`) |
| LLM (copilot chat) | Groq (`llama-3.3-70b-versatile`) |
| Backend | Python 3.11+, FastAPI, NetworkX, ChromaDB |
| Frontend | Next.js 14 App Router, React Flow, Tailwind CSS |

### Multi-agent pipeline

1. **IngestionAgent** — Gemini + rule extraction of equipment tags, failure modes, standards, actions
2. **GraphEngine** — NetworkX multi-hop Asset Knowledge Graph (`/api/v1/graph`)
3. **RAGIndexer** — ChromaDB (memory fallback) vector index over plant documents
4. **CopilotAgent** — Groq streaming chat fused with graph facts + citations
5. **RCAAgent** — Predictive warnings & RCA steps (Gemini-assisted)
6. **ComplianceAgent** — OISD-STD-105 / Factory Act Sec 87 gap detection

## Quick start

### 1. Environment

API keys are scaffolded in `.env` and `backend/.env`:

```env
GEMINI_API_KEY=...
GROQ_API_KEY=...
PORT=8001
VECTOR_DB_DIR=./vector_store/chroma
```

### 2. Backend

```bash
cd backend
python -m venv .venv

# Windows PowerShell
.\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
python main.py
```

API docs: http://localhost:8001/docs  
Health: http://localhost:8001/api/v1/health

### 3. Frontend

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000

## Seed data

| File | Purpose |
|------|---------|
| `backend/data/documents/PUMP_101A_OEM_Manual.txt` | Centrifugal pump specs & seal procedure |
| `backend/data/documents/OISD_STD_105_Extract.txt` | Rotary equipment statutory extract |
| `backend/data/documents/Incident_Report_2025_03.txt` | Bearing overheating incident IR-2025-03 |
| `backend/data/Maintenance_Work_Orders.csv` | Historical WOs 2024–2025 |

On startup the backend indexes these into ChromaDB and builds the knowledge graph automatically.

## Key API routes

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/insights` | Live dashboard metrics |
| GET | `/api/v1/graph?focus=` | React Flow graph JSON |
| POST | `/api/v1/ingest` | Upload & extract document |
| POST | `/api/v1/copilot/chat` | Graph-RAG answer + citations |
| POST | `/api/v1/copilot/stream` | SSE token stream |
| GET | `/api/v1/rca/{tag}` | Equipment RCA analysis |
| GET | `/api/v1/compliance/audit` | Full compliance audit |

## Example copilot query

> What caused the recent failure on PUMP-101A, and what is the OISD standard procedure for replacing its mechanical seal?

Answers include source file names, chunk citations, confidence, entity links, and RCA steps — all from live graph + vector retrieval (not hardcoded UI fixtures).

## Project layout

```
opsbrain-ai/
├── .env
├── backend/
│   ├── main.py
│   ├── requirements.txt
│   ├── agents/
│   ├── data/
│   └── vector_store/
└── frontend/
    ├── app/
    └── package.json
```

## Security note

Rotate any API keys that were committed to local `.env` files before deploying to a shared or public environment. Prefer secret managers in production.
