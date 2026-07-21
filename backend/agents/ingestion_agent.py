"""
Universal Document Ingestion & Entity Extraction Agent
Uses Gemini for multimodal/complex extraction with rule-based fallback.
"""
from __future__ import annotations

import csv
import json
import os
import re
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv()

gemini_key = os.getenv("GEMINI_API_KEY")


ENTITY_SCHEMA = {
    "equipment_tags": [],
    "failure_modes": [],
    "regulatory_standards": [],
    "actions_taken": [],
    "components": [],
    "zones": [],
    "work_orders": [],
    "summary": "",
}


class IngestionAgent:
    """Parse PDFs, CSVs, and technical text into structured industrial entities."""

    EQUIPMENT_RE = re.compile(
        r"\b(?:PUMP|VALVE|TURBINE|COMP|HX|SENSOR|MOTOR)-[A-Z0-9]+\b",
        re.IGNORECASE,
    )
    FAILURE_RE = re.compile(
        r"(Bearing Overheating|Seal Leakage|Cavitation|Vibration High|"
        r"Oil Contamination|Actuator Failure|Stem Packing Leak|"
        r"Seat Leakage|Sensor Fault|Fouling|Misalignment)",
        re.IGNORECASE,
    )
    STANDARD_RE = re.compile(
        r"(OISD[-_ ]?STD[-_ ]?\d+|Factory Act\s*(?:Sec(?:tion)?\.?\s*)?\d+)",
        re.IGNORECASE,
    )
    WORKORDER_RE = re.compile(r"\bWO-\d{4}-\d+\b", re.IGNORECASE)
    ZONE_RE = re.compile(r"\bZone_[A-Z0-9_]+\b")

    def __init__(self) -> None:
        self._gemini = None
        if gemini_key:
            try:
                from google import genai

                self._gemini = genai.Client(api_key=gemini_key)
            except Exception as exc:  # noqa: BLE001
                print(f"[IngestionAgent] Gemini init skipped: {exc}")

    def extract_from_text(self, text: str, source_name: str = "unknown") -> dict[str, Any]:
        """Extract entities via Gemini when available; always merge rule-based hits."""
        rule_entities = self._rule_extract(text, source_name)
        if self._gemini:
            try:
                gemini_entities = self._gemini_extract(text, source_name)
                return self._merge_entities(rule_entities, gemini_entities)
            except Exception as exc:  # noqa: BLE001
                print(f"[IngestionAgent] Gemini extract fallback: {exc}")
        return rule_entities

    def extract_from_file(self, file_path: str | Path) -> dict[str, Any]:
        path = Path(file_path)
        suffix = path.suffix.lower()
        if suffix == ".csv":
            return self.extract_from_csv(path)
        if suffix == ".pdf":
            text = self._read_pdf(path)
            return self.extract_from_text(text, path.name)
        text = path.read_text(encoding="utf-8", errors="ignore")
        return self.extract_from_text(text, path.name)

    def extract_from_csv(self, file_path: str | Path) -> dict[str, Any]:
        path = Path(file_path)
        entities = {
            "source": path.name,
            "source_type": "csv",
            "equipment_tags": [],
            "failure_modes": [],
            "regulatory_standards": [],
            "actions_taken": [],
            "components": [],
            "zones": [],
            "work_orders": [],
            "records": [],
            "summary": f"Maintenance CSV ingested from {path.name}",
        }
        with path.open(encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                record = {k.strip(): (v or "").strip() for k, v in row.items() if k}
                entities["records"].append(record)
                self._append_unique(entities["equipment_tags"], record.get("Equipment_Tag"))
                self._append_unique(entities["failure_modes"], record.get("Failure_Mode"))
                self._append_unique(entities["regulatory_standards"], record.get("Regulatory_Standard"))
                self._append_unique(entities["actions_taken"], record.get("Action_Taken"))
                self._append_unique(entities["components"], record.get("Component_Name"))
                self._append_unique(entities["zones"], record.get("Zone"))
                wo = {
                    "id": record.get("WorkOrder_ID"),
                    "equipment_tag": record.get("Equipment_Tag"),
                    "date": record.get("Date"),
                    "failure_mode": record.get("Failure_Mode"),
                    "action_taken": record.get("Action_Taken"),
                    "operator": record.get("Operator_Name"),
                    "component": record.get("Component_Name"),
                    "zone": record.get("Zone"),
                    "downtime_hours": record.get("Downtime_Hours"),
                    "standard": record.get("Regulatory_Standard"),
                }
                if wo["id"]:
                    entities["work_orders"].append(wo)
        return entities

    def _gemini_extract(self, text: str, source_name: str) -> dict[str, Any]:
        prompt = f"""You are an industrial knowledge extraction agent for OpsBrain AI.
Extract structured entities from this plant document. Return ONLY valid JSON with keys:
equipment_tags (list of tags like PUMP-101A),
failure_modes (list),
regulatory_standards (list like OISD-STD-105),
actions_taken (list of short action phrases),
components (list),
zones (list),
work_orders (list of objects with id, equipment_tag, failure_mode if present),
summary (1-2 sentences).

Document name: {source_name}
Document text:
{text[:12000]}
"""
        response = self._gemini.models.generate_content(
            model="gemini-2.0-flash",
            contents=prompt,
        )
        raw = (response.text or "").strip()
        raw = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        data = json.loads(raw)
        data["source"] = source_name
        data["source_type"] = "gemini"
        return data

    def _rule_extract(self, text: str, source_name: str) -> dict[str, Any]:
        equipment = sorted({m.group(0).upper() for m in self.EQUIPMENT_RE.finditer(text)})
        failures = sorted({m.group(0).title() for m in self.FAILURE_RE.finditer(text)})
        standards = sorted({self._normalize_standard(m.group(0)) for m in self.STANDARD_RE.finditer(text)})
        work_orders = sorted({m.group(0).upper() for m in self.WORKORDER_RE.finditer(text)})
        zones = sorted({m.group(0) for m in self.ZONE_RE.finditer(text)})
        actions: list[str] = []
        for line in text.splitlines():
            low = line.lower()
            if any(k in low for k in ("replaced", "repaired", "cleaned", "aligned", "installed", "action")):
                cleaned = line.strip(" -•*\t")
                if 20 < len(cleaned) < 220:
                    actions.append(cleaned)
        components: list[str] = []
        for token in (
            "Mechanical Seal",
            "Deep Groove Bearing",
            "Journal Bearing",
            "Impeller",
            "Suction Strainer",
            "Bearing Oil Bath",
            "Bearing RTD",
        ):
            if token.lower() in text.lower():
                components.append(token)
        return {
            "source": source_name,
            "source_type": "rule",
            "equipment_tags": equipment,
            "failure_modes": failures,
            "regulatory_standards": standards,
            "actions_taken": actions[:12],
            "components": components,
            "zones": zones,
            "work_orders": [{"id": wo} for wo in work_orders],
            "summary": f"Extracted {len(equipment)} equipment tags and {len(failures)} failure modes from {source_name}",
        }

    def _read_pdf(self, path: Path) -> str:
        text_parts: list[str] = []
        try:
            import pdfplumber

            with pdfplumber.open(path) as pdf:
                for page in pdf.pages:
                    page_text = page.extract_text() or ""
                    text_parts.append(page_text)
        except Exception:
            try:
                from PyPDF2 import PdfReader

                reader = PdfReader(str(path))
                for page in reader.pages:
                    text_parts.append(page.extract_text() or "")
            except Exception as exc:  # noqa: BLE001
                print(f"[IngestionAgent] PDF read failed: {exc}")
        return "\n".join(text_parts)

    @staticmethod
    def _normalize_standard(value: str) -> str:
        v = re.sub(r"\s+", " ", value.strip())
        v = re.sub(r"OISD[-_ ]?STD[-_ ]?", "OISD-STD-", v, flags=re.IGNORECASE)
        v = re.sub(r"Factory Act\s*Sec(?:tion)?\.?\s*", "Factory Act Sec ", v, flags=re.IGNORECASE)
        return v.upper() if v.upper().startswith("OISD") else v

    @staticmethod
    def _append_unique(bucket: list[str], value: str | None) -> None:
        if value and value not in bucket:
            bucket.append(value)

    @staticmethod
    def _merge_entities(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
        merged = dict(base)
        for key in (
            "equipment_tags",
            "failure_modes",
            "regulatory_standards",
            "actions_taken",
            "components",
            "zones",
        ):
            seen = set(merged.get(key, []))
            for item in extra.get(key, []) or []:
                if item and item not in seen:
                    merged.setdefault(key, []).append(item)
                    seen.add(item)
        if extra.get("summary"):
            merged["summary"] = extra["summary"]
        if extra.get("work_orders"):
            existing_ids = {
                (w.get("id") if isinstance(w, dict) else w)
                for w in merged.get("work_orders", [])
            }
            for wo in extra["work_orders"]:
                wid = wo.get("id") if isinstance(wo, dict) else wo
                if wid and wid not in existing_ids:
                    merged.setdefault("work_orders", []).append(wo if isinstance(wo, dict) else {"id": wo})
        merged["source_type"] = "hybrid"
        return merged
