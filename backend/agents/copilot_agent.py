"""
Hybrid Graph-RAG Expert Copilot Agent
Groq for ultra-low-latency chat; entity-aware retrieval so answers match the question.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Iterator

from dotenv import load_dotenv

load_dotenv()

groq_key = os.getenv("GROQ_API_KEY")
gemini_key = os.getenv("GEMINI_API_KEY")

EQUIPMENT_RE = re.compile(
    r"\b(?:PUMP|VALVE|TURBINE|COMP|HX|SENSOR|MOTOR)-[A-Z0-9]+\b",
    re.IGNORECASE,
)
WORKORDER_RE = re.compile(r"\bWO-\d{4}-\d+\b", re.IGNORECASE)
STANDARD_RE = re.compile(
    r"OISD[-_ ]?STD[-_ ]?\d+|Factory Act\s*Sec(?:tion)?\.?\s*\d+",
    re.IGNORECASE,
)

SYSTEM_PROMPT = """You are OpsBrain AI — Field Engineer Expert Copilot.

CRITICAL RULES:
1. Answer ONLY the user's question. Do not dump unrelated equipment history.
2. Prefer Structured Work-Order Records and Focused Graph Facts over noisy document excerpts.
3. If the question asks for a specific field (downtime, operator, date, failure mode, action), give that value first and cite the WorkOrder_ID / file.
4. Never invent numbers, operators, or work orders. If missing, say so clearly.
5. Do NOT add Root Cause Analysis steps unless the user asks about RCA, root cause, why it failed, or predictive maintenance.
6. Do NOT discuss other equipment tags unless the user asked about them or they are required for the answer.
7. Keep answers concise and operational. Cite source file names.
8. End with a single line: Confidence: High|Medium|Low
"""


class CopilotAgent:
    def __init__(self, graph_engine=None, rag_indexer=None, work_orders: list[dict[str, Any]] | None = None) -> None:
        self.graph = graph_engine
        self.rag = rag_indexer
        self._work_orders: list[dict[str, Any]] = work_orders or []
        self._groq = None
        self._gemini = None
        if groq_key:
            try:
                from groq import Groq

                self._groq = Groq(api_key=groq_key)
            except Exception as exc:  # noqa: BLE001
                print(f"[CopilotAgent] Groq init failed: {exc}")
        if gemini_key:
            try:
                from google import genai

                self._gemini = genai.Client(api_key=gemini_key)
            except Exception as exc:  # noqa: BLE001
                print(f"[CopilotAgent] Gemini init skipped: {exc}")

    def set_work_orders(self, records: list[dict[str, Any]]) -> None:
        self._work_orders = list(records)

    def _extract_entities(self, question: str) -> dict[str, Any]:
        tags = [m.group(0).upper() for m in EQUIPMENT_RE.finditer(question)]
        wos = [m.group(0).upper() for m in WORKORDER_RE.finditer(question)]
        standards = [m.group(0) for m in STANDARD_RE.finditer(question)]
        # Dedupe preserving order
        tags = list(dict.fromkeys(tags))
        wos = list(dict.fromkeys(wos))
        return {"equipment_tags": tags, "work_orders": wos, "standards": standards}

    def _wants_rca(self, question: str) -> bool:
        q = question.lower()
        # Factual field lookups should not trigger RCA padding
        factual = (
            "how many",
            "who was",
            "who is",
            "what date",
            "which operator",
            "downtime hours",
            "what failure mode was recorded",
            "list the",
            "what is the torque",
        )
        if any(f in q for f in factual):
            return False
        triggers = (
            "rca",
            "root cause",
            "why did",
            "what caused",
            "predictive",
            "recommend",
            "next step",
            "how to fix",
            "investigation",
        )
        return any(t in q for t in triggers)

    def _direct_document_snippets(self, question: str, entities: dict[str, Any]) -> list[dict[str, Any]]:
        """Pull exact lines/chunks that contain the asked facts (torque, seal steps, etc.)."""
        if not self.rag or not getattr(self.rag, "_chunks", None):
            return []
        q = question.lower()
        prefer_tags = [t.upper() for t in entities.get("equipment_tags") or []]

        # Fact-seeking patterns — require these tokens in matched text when present in the question
        must_have: list[str] = []
        if "torque" in q:
            must_have.append("torque")
        if "oisd" in q:
            must_have.append("oisd")
        if "npsh" in q or "pressure" in q:
            must_have.extend(["pressure", "bar"])

        scored: list[tuple[float, dict[str, Any]]] = []
        for chunk in self.rag._chunks:
            text = chunk.get("text") or ""
            low = text.lower()
            score = 0.0
            source_l = (chunk.get("source") or "").lower()

            if prefer_tags and not any(tag in text.upper() for tag in prefer_tags):
                if "oem" not in source_l and "oisd" not in source_l:
                    if must_have and not any(m in low for m in must_have):
                        continue

            if must_have:
                hits_must = sum(1 for m in must_have if m in low)
                if hits_must == 0:
                    continue
                score += 5.0 * hits_must

            for token in ("seal", "gland", "bearing", "procedure", "replacement", "step", "n·m", "n.m", "alarm", "vibration"):
                if token in q and token in low:
                    score += 1.5

            for tag in prefer_tags:
                if tag in text.upper():
                    score += 2.0
            if "oem" in source_l and any(k in q for k in ("oem", "manual", "torque", "seal", "procedure")):
                score += 2.0

            if score > 0:
                lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
                useful = []
                for ln in lines:
                    ll = ln.lower()
                    if must_have and any(m in ll for m in must_have):
                        useful.append(ln)
                    elif any(t in q and t in ll for t in ("seal", "gland", "torque", "bearing", "procedure")):
                        useful.append(ln)
                snippet_text = "\n".join(useful[:8]) if useful else text
                scored.append(
                    (
                        score + (3.0 if useful else 0.0),
                        {
                            "id": chunk["id"] + ("-fact" if useful else ""),
                            "text": snippet_text,
                            "source": chunk["source"],
                            "score": round(min(0.55 + score / 8, 0.99), 4),
                            "metadata": {**chunk.get("metadata", {}), "fact_lines": bool(useful)},
                        },
                    )
                )

        scored.sort(key=lambda x: x[0], reverse=True)
        return [item for _, item in scored[:5]]

    def _lookup_work_orders(self, entities: dict[str, Any], question: str) -> list[dict[str, Any]]:
        tags = set(entities["equipment_tags"])
        wos = set(entities["work_orders"])
        matches: list[dict[str, Any]] = []

        for r in self._work_orders:
            rid = (r.get("WorkOrder_ID") or "").upper()
            tag = (r.get("Equipment_Tag") or "").upper()
            if wos and rid in wos:
                matches.append(r)
            elif tags and tag in tags:
                matches.append(r)

        if not matches:
            return []

        matches = sorted(matches, key=lambda r: r.get("Date") or "", reverse=True)
        q = question.lower()
        if any(k in q for k in ("oem", "manual", "torque", "procedure", "specification", "operating pressure")):
            return matches[:2]
        if wos:
            return [r for r in matches if (r.get("WorkOrder_ID") or "").upper() in wos]

        # "What caused / recent failure" — prefer major failure events over minor sensor WOs
        if any(k in q for k in ("caused", "recent failure", "incident", "root cause", "why did")):
            priority = []
            rest = []
            for r in matches:
                mode = (r.get("Failure_Mode") or "").lower()
                try:
                    dt = float(r.get("Downtime_Hours") or 0)
                except ValueError:
                    dt = 0.0
                if mode in {"bearing overheating", "seal leakage", "cavitation", "vibration high"} or dt >= 4:
                    priority.append(r)
                else:
                    rest.append(r)
            return (priority + rest)[:6]

        return matches

    def _graph_facts_for_entities(self, entities: dict[str, Any], question: str) -> list[dict[str, Any]]:
        if not self.graph:
            return []
        focus_ids = list(entities["equipment_tags"]) + list(entities["work_orders"])
        # Normalize standards to graph node ids
        for std in entities["standards"]:
            focus_ids.append(std.replace(" ", "_").upper().replace("OISD-STD-", "OISD-STD-"))

        facts: list[dict[str, Any]] = []
        seen: set[tuple[str, str, str]] = set()

        def add_edge(u: str, v: str, data: dict[str, Any]) -> None:
            key = (u, data.get("relation", ""), v)
            if key in seen:
                return
            seen.add(key)
            facts.append(
                {
                    "source": u,
                    "relation": data.get("relation", ""),
                    "target": v,
                    "source_label": str(self.graph.graph.nodes[u].get("label", u)),
                    "target_label": str(self.graph.graph.nodes[v].get("label", v)),
                    "source_type": self.graph.graph.nodes[u].get("type"),
                    "target_type": self.graph.graph.nodes[v].get("type"),
                }
            )

        if focus_ids:
            for nid in focus_ids:
                # Try exact and common variants
                candidates = [nid]
                if nid.startswith("OISD"):
                    candidates.append(nid.replace("-", "_"))
                for node_id in candidates:
                    if not self.graph.graph.has_node(node_id):
                        # Case-insensitive node search
                        for n in self.graph.graph.nodes:
                            if str(n).upper() == node_id.upper():
                                node_id = n
                                break
                        else:
                            continue
                    for _, v, data in self.graph.graph.out_edges(node_id, data=True):
                        add_edge(node_id, v, data)
                    for u, _, data in self.graph.graph.in_edges(node_id, data=True):
                        add_edge(u, node_id, data)
            return facts[:40]

        # No equipment/WO in question — light keyword graph search (avoid flooding)
        keywords = re.findall(
            r"bearing|seal|cavitation|vibration|oisd|compliance|leakage|fouling",
            question,
            re.I,
        )
        if keywords:
            return self.graph.related_context(keywords)[:15]
        return []

    def _rag_hits(self, question: str, entities: dict[str, Any]) -> list[dict[str, Any]]:
        if not self.rag:
            return []
        focus_bits = entities["equipment_tags"] + entities["work_orders"]
        query = " ".join(focus_bits + [question]) if focus_bits else question
        hits = self.rag.query(query, n_results=8, prefer_terms=focus_bits or None)

        # Merge direct keyword hits (OEM torque/procedure lines, etc.)
        direct = self._direct_document_snippets(question, entities)
        by_id = {h.get("id"): h for h in hits}
        for h in direct:
            existing = by_id.get(h["id"])
            if not existing or float(h["score"]) > float(existing.get("score") or 0):
                by_id[h["id"]] = h
        merged = list(by_id.values())

        if focus_bits:
            def boost(h: dict[str, Any]) -> float:
                text = (h.get("text") or "").upper()
                source = (h.get("source") or "").lower()
                score = float(h.get("score") or 0)
                for term in focus_bits:
                    if term.upper() in text:
                        score += 0.35
                q = question.lower()
                if any(k in q for k in ("caused", "recent failure", "incident", "root cause")):
                    if "incident" in source:
                        score += 0.5
                    if "BEARING OVERHEATING" in text:
                        score += 0.4
                if "torque" in q and "torque" in text.lower():
                    score += 0.8
                return score

            merged = sorted(merged, key=boost, reverse=True)
        else:
            merged = sorted(merged, key=lambda h: float(h.get("score") or 0), reverse=True)
        return merged[:5]

    def build_context(self, question: str) -> dict[str, Any]:
        entities = self._extract_entities(question)
        work_orders = self._lookup_work_orders(entities, question)
        graph_facts = self._graph_facts_for_entities(entities, question)
        rag_hits = self._rag_hits(question, entities)

        entity_links = [
            {
                "from": f["source_label"],
                "relation": f["relation"],
                "to": f["target_label"],
            }
            for f in graph_facts[:15]
        ]
        sources = [
            {
                "file": hit.get("source", "unknown"),
                "chunk_id": hit.get("id"),
                "excerpt": hit.get("text", "")[:400],
                "score": hit.get("score", 0.0),
                "line_hint": hit.get("metadata", {}).get("chunk_index"),
            }
            for hit in rag_hits
        ]
        return {
            "entities": entities,
            "work_orders": work_orders,
            "graph_facts": graph_facts,
            "rag_hits": rag_hits,
            "entity_links": entity_links,
            "sources": sources,
            "wants_rca": self._wants_rca(question),
        }

    def _format_context_block(self, ctx: dict[str, Any], question: str = "") -> str:
        lines: list[str] = []
        q = question.lower()
        ents = ctx.get("entities") or {}
        if ents.get("equipment_tags") or ents.get("work_orders"):
            lines.append(
                "### Query Entities\n"
                f"Equipment: {', '.join(ents.get('equipment_tags') or ['(none)'])}\n"
                f"Work orders: {', '.join(ents.get('work_orders') or ['(none)'])}"
            )

        oem_first = any(k in q for k in ("oem", "manual", "torque", "procedure", "specification", "gland"))

        def add_docs() -> None:
            lines.append("\n### Document Excerpts (authoritative for OEM specs / procedures / standards)")
            if ctx.get("sources"):
                for i, src in enumerate(ctx["sources"], 1):
                    lines.append(
                        f"[{i}] File: {src['file']} | chunk: {src.get('line_hint')} | score: {src.get('score')}\n"
                        f"{src['excerpt']}"
                    )
            else:
                lines.append("- (no vector hits)")

        def add_wos() -> None:
            lines.append("\n### Structured Work-Order Records (authoritative for downtime/operator/dates/failure modes)")
            if ctx.get("work_orders"):
                for r in ctx["work_orders"][:12]:
                    lines.append(json.dumps(r, ensure_ascii=False))
            else:
                lines.append("- (no matching work-order rows for the named equipment/WO)")

        if oem_first:
            add_docs()
            add_wos()
        else:
            add_wos()
            add_docs()

        lines.append("\n### Focused Knowledge Graph Facts")
        if ctx.get("graph_facts"):
            for fact in ctx["graph_facts"][:25]:
                lines.append(
                    f"- ({fact['source_label']}) -[{fact['relation']}]-> ({fact['target_label']})"
                )
        else:
            lines.append("- (no focused graph matches)")
        return "\n".join(lines)

    def answer(self, question: str) -> dict[str, Any]:
        ctx = self.build_context(question)
        context_block = self._format_context_block(ctx, question=question)
        rca_note = (
            "The user asked about cause/RCA/procedure — include brief RCA next steps if evidence supports them. "
            "For 'recent failure' / 'what caused', prefer major incidents (Bearing Overheating, Seal Leakage, high downtime) "
            "and Incident Report evidence over minor sensor/calibration work orders."
            if ctx["wants_rca"]
            else "Do NOT include RCA steps; answer the asked fields only. Prefer Document Excerpts for OEM torque/spec questions."
        )
        user_prompt = (
            f"User question:\n{question}\n\n"
            f"Instruction: {rca_note}\n\n"
            f"Evidence:\n{context_block}\n\n"
            "Write the answer now. Quote exact values from evidence when present (e.g. 25 N·m, 2.0 hours, operator names)."
        )

        answer_text = ""
        model_used = "fallback"
        if self._groq:
            try:
                completion = self._groq.chat.completions.create(
                    model="llama-3.3-70b-versatile",
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": user_prompt},
                    ],
                    temperature=0.1,
                    max_tokens=900,
                )
                answer_text = (completion.choices[0].message.content or "").strip()
                model_used = "groq/llama-3.3-70b-versatile"
            except Exception as exc:  # noqa: BLE001
                print(f"[CopilotAgent] Groq error: {exc}")
                answer_text = ""

        if not answer_text and self._gemini:
            try:
                response = self._gemini.models.generate_content(
                    model="gemini-2.0-flash",
                    contents=f"{SYSTEM_PROMPT}\n\n{user_prompt}",
                )
                answer_text = (response.text or "").strip()
                model_used = "gemini-2.0-flash"
            except Exception as exc:  # noqa: BLE001
                print(f"[CopilotAgent] Gemini error: {exc}")

        if not answer_text:
            answer_text = self._fallback_answer(question, ctx)
            model_used = "fallback"

        confidence = self._confidence(ctx)
        rca_steps = self._suggest_rca(question, ctx) if ctx["wants_rca"] else []
        return {
            "answer": answer_text,
            "confidence": confidence,
            "confidence_score": {"High": 0.9, "Medium": 0.65, "Low": 0.4}[confidence],
            "sources": ctx["sources"],
            "entity_links": ctx["entity_links"],
            "matched_work_orders": ctx["work_orders"],
            "rca_steps": rca_steps,
            "model": model_used,
            "graph_fact_count": len(ctx["graph_facts"]),
            "question": question,
        }

    def stream_answer(self, question: str) -> Iterator[str]:
        # Streaming uses the same grounded answer path for consistency
        result = self.answer(question)
        text = result["answer"]
        # Yield in small chunks for SSE UX
        step = 24
        for i in range(0, len(text), step):
            yield text[i : i + step]

    def _confidence(self, ctx: dict[str, Any]) -> str:
        score = 0
        if ctx.get("work_orders"):
            score += 3
        if ctx.get("graph_facts"):
            score += 1
        if ctx.get("sources"):
            score += 1
        ents = ctx.get("entities") or {}
        if ents.get("equipment_tags") or ents.get("work_orders"):
            score += 1
        if score >= 4:
            return "High"
        if score >= 2:
            return "Medium"
        return "Low"

    def _suggest_rca(self, question: str, ctx: dict[str, Any]) -> list[str]:
        if not self._wants_rca(question):
            return []
        tags = (ctx.get("entities") or {}).get("equipment_tags") or []
        tag = tags[0] if tags else "the asset"
        steps = [
            f"Confirm tag {tag}, isolation/LOTO status, and latest linked work order.",
            "Compare the last 5 maintenance events for repeating Failure_Mode patterns.",
        ]
        modes = {
            (r.get("Failure_Mode") or "").lower()
            for r in ctx.get("work_orders") or []
        }
        q = question.lower()
        if "bearing" in q or any("bearing" in m for m in modes):
            steps.append("Check lubricant level/condition, bearing temperature trend, and post-seal alignment.")
        if "seal" in q or any("seal" in m for m in modes):
            steps.append("Verify seal flush plan, gland leak rate, and OEM torque/leak-test steps.")
        if "oisd" in q or "compliance" in q:
            steps.append("Cross-check inspection intervals against OISD-STD-105 and close CAPA within 30 days if overdue.")
        steps.append("Record verified root cause and CAPA in CMMS / knowledge graph.")
        return steps

    def _fallback_answer(self, question: str, ctx: dict[str, Any]) -> str:
        parts = [f"Regarding your question: {question}\n"]
        if ctx.get("work_orders"):
            parts.append("From maintenance records:")
            for r in ctx["work_orders"][:5]:
                parts.append(
                    f"- {r.get('WorkOrder_ID')}: {r.get('Equipment_Tag')} on {r.get('Date')} — "
                    f"{r.get('Failure_Mode')}; action: {r.get('Action_Taken')}; "
                    f"operator: {r.get('Operator_Name')}; downtime: {r.get('Downtime_Hours')} h "
                    f"(source: Maintenance_Work_Orders.csv)"
                )
        elif ctx.get("sources"):
            parts.append("Supporting excerpts:")
            for src in ctx["sources"][:3]:
                parts.append(f"- `{src['file']}`: {src['excerpt'][:200]}...")
        else:
            parts.append(
                "I could not find matching work orders or documents for that question. "
                "Try including an equipment tag (e.g., VALVE-V203) or work order ID."
            )
        parts.append(f"\nConfidence: {self._confidence(ctx)}")
        return "\n".join(parts)
