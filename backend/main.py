"""
OpsBrain AI — FastAPI application
Autonomous Knowledge Intelligence Platform for Industrial Assets & Operations
"""
from __future__ import annotations

import csv
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DOCS_DIR = DATA_DIR / "documents"
UPLOAD_DIR = DATA_DIR / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

gemini_key = os.getenv("GEMINI_API_KEY")
groq_key = os.getenv("GROQ_API_KEY")
PORT = int(os.getenv("PORT", "8000"))
VECTOR_DB_DIR = os.getenv("VECTOR_DB_DIR", str(BASE_DIR / "vector_store" / "chroma"))

from agents.ingestion_agent import IngestionAgent
from agents.graph_engine import GraphEngine
from agents.copilot_agent import CopilotAgent
from agents.rca_agent import RCAAgent
from agents.compliance_agent import ComplianceAgent
from vector_store.rag_indexer import RAGIndexer

ingestion_agent = IngestionAgent()
graph_engine = GraphEngine()
rag_indexer = RAGIndexer(persist_dir=VECTOR_DB_DIR)
rca_agent = RCAAgent(graph_engine=graph_engine)
compliance_agent = ComplianceAgent(graph_engine=graph_engine)
copilot_agent = CopilotAgent(graph_engine=graph_engine, rag_indexer=rag_indexer)

BOOTSTRAP_STATUS: dict[str, Any] = {"ready": False, "details": {}}


def _load_csv_records(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as fh:
        return [{k.strip(): (v or "").strip() for k, v in row.items() if k} for row in csv.DictReader(fh)]


def bootstrap_knowledge() -> dict[str, Any]:
    """Index seed documents, build graph, warm RCA/compliance agents."""
    graph_engine.reset()
    details: dict[str, Any] = {"documents": {}, "csv": None}

    if DOCS_DIR.exists():
        for path in sorted(DOCS_DIR.iterdir()):
            if path.suffix.lower() not in {".txt", ".md", ".pdf"}:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            chunks = rag_indexer.index_document(text, path.name)
            entities = ingestion_agent.extract_from_file(path)
            graph_stats = graph_engine.ingest_entities(entities)
            compliance_agent.load_document(path.name, text)
            details["documents"][path.name] = {
                "chunks": chunks,
                "entities": {
                    "equipment": entities.get("equipment_tags", []),
                    "failure_modes": entities.get("failure_modes", []),
                    "standards": entities.get("regulatory_standards", []),
                },
                "graph": graph_stats,
            }

    if UPLOAD_DIR.exists():
        for path in sorted(UPLOAD_DIR.iterdir()):
            if path.is_file() and path.suffix.lower() in {".txt", ".md", ".csv", ".pdf"}:
                try:
                    entities = ingestion_agent.extract_from_file(path)
                    if path.suffix.lower() != ".csv":
                        text = path.read_text(encoding="utf-8", errors="ignore")
                        rag_indexer.index_document(text, path.name)
                        compliance_agent.load_document(path.name, text)
                    else:
                        rows = entities.get("records", [])
                        blob = "\n".join(json.dumps(r) for r in rows)
                        rag_indexer.index_document(blob, path.name)
                    graph_engine.ingest_entities(entities)
                except Exception as exc:  # noqa: BLE001
                    details.setdefault("upload_errors", []).append(f"{path.name}: {exc}")

    csv_path = DATA_DIR / "Maintenance_Work_Orders.csv"
    records = _load_csv_records(csv_path)
    if records:
        entities = ingestion_agent.extract_from_csv(csv_path)
        graph_stats = graph_engine.ingest_entities(entities)
        blob = "\n".join(
            f"{r.get('WorkOrder_ID')} {r.get('Equipment_Tag')} {r.get('Date')} "
            f"{r.get('Failure_Mode')} {r.get('Action_Taken')} {r.get('Operator_Name')} "
            f"{r.get('Component_Name')} {r.get('Zone')} {r.get('Regulatory_Standard')}"
            for r in records
        )
        chunks = rag_indexer.index_document(blob, csv_path.name)
        rca_agent.load_work_orders(records)
        compliance_agent.load_work_orders(records)
        copilot_agent.set_work_orders(records)
        details["csv"] = {
            "path": csv_path.name,
            "records": len(records),
            "chunks": chunks,
            "graph": graph_stats,
        }

    details["graph_stats"] = graph_engine.stats()
    details["rag_stats"] = rag_indexer.stats()
    BOOTSTRAP_STATUS["ready"] = True
    BOOTSTRAP_STATUS["details"] = details
    return details


@asynccontextmanager
async def lifespan(app: FastAPI):
    print("[OpsBrain] Bootstrapping Asset Knowledge Graph & RAG index...")
    bootstrap_knowledge()
    print("[OpsBrain] Ready.", BOOTSTRAP_STATUS["details"].get("graph_stats"))
    yield


app = FastAPI(
    title="OpsBrain AI",
    description="Autonomous Knowledge Intelligence Platform for Industrial Assets & Operations",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1)
    stream: bool = False


class RCARequest(BaseModel):
    equipment_tag: str = Field(..., min_length=1)


class ComplianceCheckRequest(BaseModel):
    Equipment_Tag: str | None = None
    Failure_Mode: str | None = None
    Action_Taken: str | None = None
    Operator_Name: str | None = None
    Date: str | None = None


@app.get("/api/v1/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "OpsBrain AI",
        "ready": BOOTSTRAP_STATUS["ready"],
        "gemini_configured": bool(gemini_key),
        "groq_configured": bool(groq_key),
        "graph": graph_engine.stats(),
        "rag": rag_indexer.stats(),
    }


@app.post("/api/v1/bootstrap")
def rebootstrap() -> dict[str, Any]:
    details = bootstrap_knowledge()
    return {"status": "rebuilt", "details": details}


@app.get("/api/v1/insights")
def insights() -> dict[str, Any]:
    graph_stats = graph_engine.stats()
    rca_overview = rca_agent.plant_overview()
    audit = compliance_agent.run_audit()
    return {
        "equipment_entities": graph_stats.get("equipment_count", 0),
        "work_orders": graph_stats.get("work_order_count", 0),
        "failure_patterns": graph_stats.get("failure_pattern_count", 0),
        "standards": graph_stats.get("standard_count", 0),
        "total_nodes": graph_stats.get("total_nodes", 0),
        "total_edges": graph_stats.get("total_edges", 0),
        "failure_modes": graph_stats.get("failure_modes", []),
        "by_type": graph_stats.get("by_type", {}),
        "top_failure_patterns": rca_overview.get("top_failure_patterns", []),
        "high_risk_assets": rca_overview.get("high_risk_assets", []),
        "compliance_flags": audit.get("flag_count", 0),
        "compliance_by_severity": audit.get("by_severity", {}),
        "compliance_cards": audit.get("summary_cards", []),
        "rag": rag_indexer.stats(),
        "documents_indexed": list(rag_indexer.stats().get("sources", {}).keys()),
    }


@app.get("/api/v1/graph")
def get_graph(
    focus: str | None = Query(default=None),
    mode: str = Query(default="auto", pattern="^(auto|overview|focus)$"),
) -> dict[str, Any]:
    return graph_engine.to_frontend_payload(focus=focus, mode=mode)


@app.get("/api/v1/graph/equipment")
def list_equipment() -> dict[str, Any]:
    return {"equipment": graph_engine.list_equipment()}


@app.get("/api/v1/graph/node/{node_id}")
def get_node(node_id: str) -> dict[str, Any]:
    if not graph_engine.graph.has_node(node_id):
        raise HTTPException(status_code=404, detail=f"Node {node_id} not found")
    payload = graph_engine.get_neighborhood(node_id)
    node_data = dict(graph_engine.graph.nodes[node_id])
    return {"node": {"id": node_id, **node_data}, "neighborhood": payload}


@app.get("/api/v1/documents")
def list_documents() -> dict[str, Any]:
    docs = []
    for folder in (DOCS_DIR, UPLOAD_DIR):
        if not folder.exists():
            continue
        for path in sorted(folder.iterdir()):
            if path.is_file():
                docs.append(
                    {
                        "name": path.name,
                        "path": str(path.relative_to(BASE_DIR)),
                        "size": path.stat().st_size,
                        "origin": "seed" if folder == DOCS_DIR else "upload",
                        "modified": path.stat().st_mtime,
                    }
                )
    csv_path = DATA_DIR / "Maintenance_Work_Orders.csv"
    if csv_path.exists():
        docs.insert(
            0,
            {
                "name": csv_path.name,
                "path": str(csv_path.relative_to(BASE_DIR)),
                "size": csv_path.stat().st_size,
                "origin": "seed",
                "modified": csv_path.stat().st_mtime,
            },
        )
    return {"documents": docs, "rag": rag_indexer.stats()}


@app.get("/api/v1/documents/{name}/content")
def document_content(name: str) -> dict[str, Any]:
    candidates = [DOCS_DIR / name, UPLOAD_DIR / name, DATA_DIR / name]
    path = next((p for p in candidates if p.exists()), None)
    if not path:
        raise HTTPException(status_code=404, detail="Document not found")
    if path.suffix.lower() == ".csv":
        records = _load_csv_records(path)
        return {"name": name, "type": "csv", "records": records, "preview": records[:25]}
    text = path.read_text(encoding="utf-8", errors="ignore")
    return {"name": name, "type": "text", "content": text, "chars": len(text)}


@app.post("/api/v1/ingest")
async def ingest_document(file: UploadFile = File(...)) -> dict[str, Any]:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing filename")
    suffix = Path(file.filename).suffix.lower()
    if suffix not in {".txt", ".md", ".csv", ".pdf"}:
        raise HTTPException(status_code=400, detail="Supported: .txt, .md, .csv, .pdf")

    dest = UPLOAD_DIR / Path(file.filename).name
    content = await file.read()
    dest.write_bytes(content)

    try:
        entities = ingestion_agent.extract_from_file(dest)
        if suffix == ".csv":
            records = entities.get("records", [])
            blob = "\n".join(json.dumps(r) for r in records)
            chunks = rag_indexer.index_document(blob, dest.name)
            existing = {r.get("WorkOrder_ID") for r in rca_agent._work_orders}
            for r in records:
                if r.get("WorkOrder_ID") not in existing:
                    rca_agent._work_orders.append(r)
            compliance_agent.load_work_orders(rca_agent._work_orders)
            copilot_agent.set_work_orders(rca_agent._work_orders)
        else:
            text = dest.read_text(encoding="utf-8", errors="ignore")
            chunks = rag_indexer.index_document(text, dest.name)
            compliance_agent.load_document(dest.name, text)

        graph_stats = graph_engine.ingest_entities(entities)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"Ingestion failed: {exc}") from exc

    return {
        "status": "ingested",
        "filename": dest.name,
        "chunks_indexed": chunks,
        "entities": entities,
        "graph": graph_stats,
        "graph_payload": graph_engine.to_frontend_payload(),
    }


@app.post("/api/v1/copilot/chat")
def copilot_chat(req: ChatRequest) -> dict[str, Any]:
    return copilot_agent.answer(req.message)


@app.post("/api/v1/copilot/stream")
async def copilot_stream(req: ChatRequest):
    result = copilot_agent.answer(req.message)

    def event_generator():
        meta = {
            "confidence": result["confidence"],
            "sources": result["sources"],
            "entity_links": result["entity_links"],
            "rca_steps": result.get("rca_steps") or [],
            "matched_work_orders": result.get("matched_work_orders") or [],
            "model": result.get("model"),
            "question": req.message,
        }
        yield f"event: meta\ndata: {json.dumps(meta)}\n\n"
        text = result.get("answer") or ""
        step = 28
        for i in range(0, len(text), step):
            yield f"event: token\ndata: {json.dumps({'token': text[i:i+step]})}\n\n"
        yield "event: done\ndata: {}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.get("/api/v1/rca/overview")
def rca_overview() -> dict[str, Any]:
    return rca_agent.plant_overview()


@app.post("/api/v1/rca/analyze")
def rca_analyze(req: RCARequest) -> dict[str, Any]:
    return rca_agent.analyze_equipment(req.equipment_tag)


@app.get("/api/v1/rca/{equipment_tag}")
def rca_get(equipment_tag: str) -> dict[str, Any]:
    return rca_agent.analyze_equipment(equipment_tag)


@app.get("/api/v1/compliance/audit")
def compliance_audit() -> dict[str, Any]:
    return compliance_agent.run_audit()


@app.post("/api/v1/compliance/check")
def compliance_check(req: ComplianceCheckRequest) -> dict[str, Any]:
    flags = compliance_agent.check_record(req.model_dump())
    return {"flags": flags, "flag_count": len(flags)}


@app.get("/api/v1/work-orders")
def work_orders(equipment_tag: str | None = None) -> dict[str, Any]:
    records = list(rca_agent._work_orders)
    if equipment_tag:
        tag = equipment_tag.upper()
        records = [r for r in records if (r.get("Equipment_Tag") or "").upper() == tag]
    return {"count": len(records), "work_orders": records}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=PORT, reload=True)
