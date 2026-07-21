# OpsBrain AI

**Autonomous Knowledge Intelligence Platform for Industrial Assets & Operations**

OpsBrain AI is a pure-software MVP that turns fragmented plant documents into a living **Asset Knowledge Graph** and a **Field Engineer Expert Copilot**. It helps reduce downtime, information silos, and knowledge loss from a retiring workforce by linking equipment tags, work orders, failure modes, root causes, and regulatory rules into one operational brain.

---

## Table of contents

1. [What it solves](#what-it-solves)
2. [Key features](#key-features)
3. [Tech stack](#tech-stack)
4. [System architecture](#system-architecture)
5. [Multi-agent pipeline](#multi-agent-pipeline)
6. [Project structure](#project-structure)
7. [Prerequisites](#prerequisites)
8. [Environment configuration](#environment-configuration)
9. [Installation & run](#installation--run)
10. [Using the application](#using-the-application)
11. [Seed industrial data](#seed-industrial-data)
12. [API reference](#api-reference)
13. [How Graph-RAG answers work](#how-graph-rag-answers-work)
14. [Knowledge graph views](#knowledge-graph-views)
15. [Example queries](#example-queries)
16. [Troubleshooting](#troubleshooting)
17. [Security](#security)
18. [Roadmap ideas](#roadmap-ideas)
19. [License](#license)

---

## What it solves

Industrial sites typically store critical knowledge across:

- OEM manuals and P&ID extracts
- CMMS / maintenance work-order CSVs
- Incident and inspection reports
- Statutory standards (e.g. OISD, Factory Act)

That creates three recurring problems:

| Problem | OpsBrain response |
|---------|-------------------|
| **Downtime** from slow root-cause lookup | Copilot answers with cited work orders, OEM steps, and graph links |
| **Information silos** across teams | Unified Asset Knowledge Graph + shared document index |
| **Knowledge loss** when experts retire | Persistent graph + RAG over historical failures and procedures |

---

## Key features

- **Document ingestion** — drag-and-drop `.txt`, `.md`, `.csv`, `.pdf`; entity extraction via Gemini + rules
- **Asset Knowledge Graph** — NetworkX multi-hop graph (equipment ↔ work orders ↔ failure modes ↔ standards ↔ zones)
- **Hybrid Graph-RAG Copilot** — Groq LLM grounded on structured WO rows + vector chunks + graph facts
- **RCA intelligence** — failure distribution, predictive warnings, Gemini-assisted reasoning
- **Compliance inspector** — OISD-STD-105 / Factory Act Sec 87 gap flags
- **Live dashboard** — metrics, graph, chat, and compliance all fed from the API (no hardcoded fixtures)

---

## Tech stack

| Layer | Technology |
|-------|------------|
| Primary LLM (extraction, RCA) | Google Gemini via `google-genai` |
| Fast conversational LLM | Groq (`llama-3.3-70b-versatile`) |
| Backend | Python 3.11+, FastAPI, Pydantic, AsyncIO patterns |
| Knowledge graph | NetworkX (in-memory MVP; Neo4j-ready modeling) |
| Vector store | ChromaDB (persistent) with in-memory TF overlap fallback |
| Document parsing | pdfplumber / PyPDF2, CSV, plain text |
| Frontend | Next.js 14 (App Router), React 18, Tailwind CSS, Lucide |
| Graph UI | React Flow (overview + focused neighborhood layouts) |

---

## System architecture

```text
┌─────────────────────────────────────────────────────────────────┐
│                     Next.js Dashboard (:3000)                   │
│  Upload · Knowledge Graph · Expert Copilot · Compliance Panel   │
└────────────────────────────┬────────────────────────────────────┘
                             │ REST / JSON
┌────────────────────────────▼────────────────────────────────────┐
│                    FastAPI Backend (:8001)                      │
│  /ingest  /graph  /copilot  /rca  /compliance  /insights        │
└───┬──────────┬──────────┬──────────┬──────────┬─────────────────┘
    │          │          │          │          │
    ▼          ▼          ▼          ▼          ▼
 Ingestion  GraphEngine  RAGIndexer  RCAAgent  Compliance
  Agent      (NetworkX)  (ChromaDB)  (Gemini)   Agent
    │          │          │
    └──── Gemini ─────────┘          Groq ──► Copilot answers
```

**Default ports**

| Service | URL |
|---------|-----|
| Frontend | http://localhost:3000 |
| Backend API | http://localhost:8001 |
| Interactive API docs (Swagger) | http://localhost:8001/docs |
| Health check | http://localhost:8001/api/v1/health |

> **Note:** This project defaults to **port 8001** so it does not collide with other local services on 8000. Change `PORT` in `.env` if needed.

---

## Multi-agent pipeline

### 1. Universal Document Ingestion Agent (`ingestion_agent.py`)

- Parses PDFs, CSVs, and technical text
- Extracts structured entities:
  - `Equipment_Tag` (e.g. `PUMP-101A`, `VALVE-V203`)
  - `Failure_Mode` (e.g. Bearing Overheating, Seal Leakage)
  - `Regulatory_Standard` (e.g. OISD-STD-105, Factory Act Sec 87)
  - `Action_Taken`, `Component_Name`, zones, work-order IDs
- Uses **Gemini** when available, with a **rule-based fallback** so the MVP still works during LLM outages

### 2. Asset Knowledge Graph Engine (`graph_engine.py`)

Builds relationships such as:

```text
(PUMP-101A) -[HAS_MAINTENANCE_LOG]-> (WO-2025-099)
(PUMP-101A) -[LOCATED_IN]-> (Zone_A_CokeOven)
(WO-2025-099) -[FAILED_DUE_TO]-> (Bearing Overheating)
(PUMP-101A) -[GOVERNED_BY]-> (OISD-STD-105)
```

Exposes clean React Flow payloads:

- **`mode=overview`** — equipment + zones + standards only (uncluttered plant map)
- **`mode=focus`** — capped 1-hop neighborhood around a selected asset

### 3. Hybrid Graph-RAG Copilot (`copilot_agent.py`)

- Resolves equipment / work-order entities from the user question
- Injects **authoritative structured work-order rows** for downtime, operators, dates
- Retrieves and re-ranks ChromaDB chunks (with line-level fact boost for torque/OEM specs)
- Calls **Groq** for the final answer (Gemini fallback if Groq fails)
- Returns confidence, citations, entity links, matched WOs, and RCA steps **only when asked**

### 4. RCA Predictor (`rca_agent.py`)

- Aggregates historical WOs per equipment tag
- Emits predictive warnings and RCA step lists
- Optional Gemini narrative for reliability engineering insight

### 5. Compliance Inspector (`compliance_agent.py`)

Cross-checks records and incident text against rules derived from:

- OISD-STD-105 (inspection intervals, bearing trip + RCA, recurrence within 90 days, WO completeness)
- Factory Act Section 87 (documentation / safe operation linkage)

---

## Project structure

```text
opsbrain-ai/
├── .env                          # Root env (gitignored) — API keys + ports
├── .gitignore
├── README.md
├── backend/
│   ├── .env                      # Backend env (gitignored)
│   ├── main.py                   # FastAPI app, bootstrap, all routes
│   ├── requirements.txt
│   ├── agents/
│   │   ├── __init__.py
│   │   ├── ingestion_agent.py    # Document → entities
│   │   ├── graph_engine.py       # NetworkX knowledge graph
│   │   ├── copilot_agent.py      # Graph-RAG + Groq chat
│   │   ├── rca_agent.py          # Root cause / predictive maint.
│   │   └── compliance_agent.py   # Regulatory gap detection
│   ├── data/
│   │   ├── Maintenance_Work_Orders.csv
│   │   ├── documents/
│   │   │   ├── PUMP_101A_OEM_Manual.txt
│   │   │   ├── OISD_STD_105_Extract.txt
│   │   │   └── Incident_Report_2025_03.txt
│   │   └── uploads/              # Runtime uploads
│   └── vector_store/
│       ├── __init__.py
│       ├── rag_indexer.py        # ChromaDB / memory indexer
│       └── chroma/               # Persistent vector DB (local)
└── frontend/
    ├── .env.local                # NEXT_PUBLIC_API_URL (gitignored)
    ├── package.json
    ├── next.config.js            # Proxies /api/v1 → backend
    ├── tailwind.config.js
    ├── lib/
    │   └── api.ts                # Typed client for live backend calls
    └── app/
        ├── layout.tsx
        ├── page.tsx              # Main OpsBrain dashboard
        ├── globals.css
        └── components/
            ├── KnowledgeGraphView.tsx
            ├── ExpertCopilot.tsx
            ├── DocumentUploader.tsx
            └── CompliancePanel.tsx
```

---

## Prerequisites

- **Python** 3.11+ (3.10 may work; 3.11+ recommended)
- **Node.js** 18+ and npm
- **Gemini API key** — [Google AI Studio](https://aistudio.google.com/)
- **Groq API key** — [Groq Console](https://console.groq.com/)
- Windows PowerShell, macOS, or Linux shell

---

## Environment configuration

Create / edit these files (they are **gitignored** — never commit real keys):

### Root `.env` and `backend/.env`

```env
GEMINI_API_KEY=your_gemini_key_here
GROQ_API_KEY=your_groq_key_here
PORT=8001
VECTOR_DB_DIR=./vector_store/chroma
```

### `frontend/.env.local`

```env
NEXT_PUBLIC_API_URL=http://localhost:8001
```

| Variable | Used by | Purpose |
|----------|---------|---------|
| `GEMINI_API_KEY` | Ingestion, RCA, Copilot fallback | Multimodal / heavy reasoning |
| `GROQ_API_KEY` | Copilot | Low-latency chat completions |
| `PORT` | FastAPI / uvicorn | Backend listen port |
| `VECTOR_DB_DIR` | RAG indexer | Chroma persistence path |
| `NEXT_PUBLIC_API_URL` | Next.js client | Browser → backend base URL |

Backend loads env with:

```python
from dotenv import load_dotenv
load_dotenv()
gemini_key = os.getenv("GEMINI_API_KEY")
groq_key = os.getenv("GROQ_API_KEY")
```

---

## Installation & run

### 1. Clone the repository

```bash
git clone https://github.com/YOUR_USER/opsbrain-ai.git
cd opsbrain-ai
```

### 2. Configure API keys

Copy the env examples above into `.env`, `backend/.env`, and `frontend/.env.local`, then paste your keys.

### 3. Start the backend

**Windows (PowerShell):**

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python main.py
```

**macOS / Linux:**

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

On startup the backend automatically:

1. Indexes seed documents into ChromaDB
2. Extracts entities and builds the NetworkX graph
3. Loads work orders into RCA + compliance + copilot agents

Verify:

```bash
curl http://localhost:8001/api/v1/health
```

You should see `"service": "OpsBrain AI"` and `"ready": true`.

### 4. Start the frontend

```bash
cd frontend
npm install
npm run dev
```

Open **http://localhost:3000**.

### 5. Optional: production-style frontend build

```bash
cd frontend
npm run build
npm start
```

---

## Using the application

### Dashboard header

- Live **Backend / Gemini / Groq** status chips
- Clear focus control when an equipment node is selected

### Document intake

1. Drag-and-drop or choose a file (`.txt`, `.md`, `.csv`, `.pdf`)
2. Backend extracts entities, updates the graph, and indexes RAG chunks
3. Click a listed document to preview live file content

### Asset Knowledge Graph

- **Overview** — clean plant map (equipment, zones, standards)
- **Focus** — click an equipment tag (or use “Jump to equipment”) for maintenance neighborhood
- Node click updates selected-asset context and compliance/RCA panels

### Field Engineer Expert Copilot

- Type any plant question (or use suggestion chips)
- Answers are generated live from matched work orders + documents + graph
- UI shows confidence, model used, matched WOs, citations, and RCA steps when relevant

### Maintenance & Compliance panel

- Live audit flags (severity-ranked)
- Work-order table filtered by focused equipment
- RCA warnings when an equipment tag is in focus

---

## Seed industrial data

| File | Description |
|------|-------------|
| `backend/data/documents/PUMP_101A_OEM_Manual.txt` | Centrifugal pump PUMP-101A specs, seal procedure, bearing limits, alarms |
| `backend/data/documents/OISD_STD_105_Extract.txt` | Rotary equipment inspection & maintenance statutory extract |
| `backend/data/documents/Incident_Report_2025_03.txt` | IR-2025-03 bearing overheating / vibration incident on PUMP-101A |
| `backend/data/Maintenance_Work_Orders.csv` | Historical WOs 2024–2025 (tags, failure modes, actions, operators, downtime) |

CSV columns:

```text
WorkOrder_ID, Equipment_Tag, Date, Failure_Mode, Action_Taken,
Operator_Name, Component_Name, Zone, Downtime_Hours, Regulatory_Standard
```

---

## API reference

Base URL: `http://localhost:8001`

### Health & bootstrap

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/v1/health` | Service status, graph/RAG stats, API key presence |
| `POST` | `/api/v1/bootstrap` | Rebuild graph + re-index documents from disk |

### Insights & documents

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/v1/insights` | Dashboard cards: equipment, failures, compliance |
| `GET` | `/api/v1/documents` | List seed + uploaded documents |
| `GET` | `/api/v1/documents/{name}/content` | Live file / CSV preview |
| `POST` | `/api/v1/ingest` | `multipart/form-data` file upload → extract + index |

### Knowledge graph

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/v1/graph?mode=overview` | Clean plant overview JSON |
| `GET` | `/api/v1/graph?mode=focus&focus=PUMP-101A` | Focused neighborhood |
| `GET` | `/api/v1/graph/equipment` | Equipment list for UI jump menu |
| `GET` | `/api/v1/graph/node/{id}` | Node metadata + neighborhood |

### Copilot

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/api/v1/copilot/chat` | JSON `{ "message": "..." }` → grounded answer |
| `POST` | `/api/v1/copilot/stream` | SSE stream of the same grounded answer |

**Chat response fields (high level):**

```json
{
  "answer": "...",
  "confidence": "High",
  "confidence_score": 0.9,
  "sources": [{ "file": "...", "excerpt": "...", "score": 0.9 }],
  "entity_links": [{ "from": "...", "relation": "...", "to": "..." }],
  "matched_work_orders": [{ "WorkOrder_ID": "WO-2024-088" }],
  "rca_steps": [],
  "model": "groq/llama-3.3-70b-versatile"
}
```

### RCA & compliance

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/v1/rca/overview` | Plant-wide failure patterns / risk list |
| `GET` | `/api/v1/rca/{equipment_tag}` | Per-asset RCA analysis |
| `POST` | `/api/v1/rca/analyze` | JSON `{ "equipment_tag": "PUMP-101A" }` |
| `GET` | `/api/v1/compliance/audit` | Full compliance audit + flags |
| `POST` | `/api/v1/compliance/check` | Ad-hoc single-record check |
| `GET` | `/api/v1/work-orders?equipment_tag=` | Live work-order table |

Interactive exploration: **http://localhost:8001/docs**

---

## How Graph-RAG answers work

1. **Parse the question** for equipment tags (`PUMP-101A`), work orders (`WO-2025-099`), and standards.
2. **Lookup structured CSV rows** for those entities (authoritative for downtime, operator, dates).
3. **Collect focused graph edges** around those entities (not the whole noisy graph).
4. **Query ChromaDB** and boost chunks that contain the same tags / fact keywords (e.g. `torque`).
5. **Prompt Groq** with strict instructions: answer only the question; cite sources; do not invent values; add RCA only when asked.
6. **Return** answer + confidence + citations + matched WOs to the UI.

This design prevents the common failure mode of “always talking about PUMP-101A” when the user asked about another asset.

---

## Knowledge graph views

| View | When | What you see |
|------|------|----------------|
| **Overview** | Default / Overview button | Equipment, zones, standards — sparse `LOCATED_IN` / `GOVERNED_BY` edges |
| **Focus** | Click equipment or jump menu | Selected asset at center; recent WOs, failure modes, components, standards |

Noise filters:

- Action text nodes are not rendered in the UI graph
- Document nodes are hidden from default overview/focus
- Work orders / components / failure modes are capped in focus mode

---

## Example queries

Try these in the Expert Copilot:

```text
How many downtime hours did VALVE-V203 have and who was the operator?

What failure mode was recorded on WO-2025-099?

What is the gland bolt torque for mechanical seal replacement on PUMP-101A?

What caused the recent failure on PUMP-101A?

Which OISD-STD-105 compliance gaps are open after the March 2025 incident?
```

Expected behavior:

- Factual lookups return exact WO fields
- OEM/spec questions pull lines from `PUMP_101A_OEM_Manual.txt`
- Cause questions prefer major incidents (e.g. Bearing Overheating) over minor sensor tickets
- RCA step lists appear only for cause / RCA-style questions

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| Frontend shows “Backend offline” | API not running or wrong port | Start `python main.py`; confirm `NEXT_PUBLIC_API_URL=http://localhost:8001` |
| Copilot errors / fallback model | Missing/invalid `GROQ_API_KEY` | Set key in `backend/.env`, restart backend |
| Weak extraction quality | Missing `GEMINI_API_KEY` | Set Gemini key; rule extractor still runs as fallback |
| Empty / stale graph after editing seed files | Indexes not rebuilt | `POST /api/v1/bootstrap` or restart backend |
| Port already in use | Another process on 8001/3000 | Change `PORT` or stop the other process |
| Chroma errors on Windows | Lock / path issues | Delete `backend/vector_store/chroma` and restart (memory fallback also works) |
| Graph looks crowded again | Old full-graph payload cached | Hard refresh browser; ensure backend has latest `graph_engine.py` |

---

## Security

- Keep `.env`, `backend/.env`, and `frontend/.env.local` out of git (already listed in `.gitignore`).
- **Rotate any keys** that were ever pasted into chat, screenshots, or shared folders before publishing the repo.
- For production: use a secret manager, restrict CORS, put the API behind auth, and do not expose raw keys to the browser.
- Uploaded files land in `backend/data/uploads/` — treat them as sensitive plant data.

---

## Roadmap ideas

- Neo4j persistence for multi-user / multi-plant graphs
- Native PDF drawing (P&ID) multimodal extraction with Gemini vision
- Role-based access (field tech vs reliability engineer vs auditor)
- Streaming token UI for copilot (SSE endpoint already available)
- CMMS webhooks for continuous work-order sync
- Evaluation harness for grounded answer accuracy

---

## License

This MVP is provided for demonstration and internal evaluation. Add an explicit license file (MIT / Apache-2.0 / proprietary) before public distribution.

---

## Quick reference

```powershell
# Backend
cd backend
.\.venv\Scripts\Activate.ps1
python main.py

# Frontend (new terminal)
cd frontend
npm run dev
```

- App: http://localhost:3000
- API: http://localhost:8001/docs

Built as a production-oriented MVP for industrial knowledge intelligence — ingest once, query anything, cite everything.
