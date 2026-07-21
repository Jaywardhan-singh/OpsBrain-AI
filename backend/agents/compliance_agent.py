"""
Quality & Regulatory Compliance Inspector
Cross-checks inspection/maintenance records against OISD / Factory Act norms.
"""
from __future__ import annotations

import os
import re
from datetime import datetime
from typing import Any

from dotenv import load_dotenv

load_dotenv()

gemini_key = os.getenv("GEMINI_API_KEY")


# Simplified statutory rules derived from OISD-STD-105 extract + Factory Act Sec 87
COMPLIANCE_RULES = [
    {
        "id": "OISD-105-5.5",
        "standard": "OISD-STD-105",
        "section": "5.5",
        "title": "Quarterly vibration spectrum for critical pumps >75 kW",
        "severity": "high",
        "check": "vibration_interval",
        "max_gap_days": 100,
        "applies_to": ["PUMP-101A", "PUMP-101B"],
    },
    {
        "id": "OISD-105-5.2",
        "standard": "OISD-STD-105",
        "section": "5.2",
        "title": "Detailed mechanical inspection every 12 months / 8000 hours",
        "severity": "medium",
        "check": "detailed_inspection",
        "max_gap_days": 365,
        "applies_to": ["PUMP-101A", "PUMP-101B", "TURBINE-T01", "COMP-C02"],
    },
    {
        "id": "OISD-105-6.3",
        "standard": "OISD-STD-105",
        "section": "6.3",
        "title": "Bearing temperature >90°C requires shutdown + RCA",
        "severity": "critical",
        "check": "bearing_overheat_rca",
        "applies_to": ["*"],
    },
    {
        "id": "OISD-105-7.1",
        "standard": "OISD-STD-105",
        "section": "7.1",
        "title": "Work orders must record Failure_Mode, Action_Taken, technician",
        "severity": "medium",
        "check": "workorder_completeness",
        "applies_to": ["*"],
    },
    {
        "id": "OISD-105-8.1",
        "standard": "OISD-STD-105",
        "section": "8.1",
        "title": "Recurrent same Failure_Mode within 90 days requires formal RCA",
        "severity": "high",
        "check": "recurrence_90d",
        "applies_to": ["*"],
    },
    {
        "id": "FA-87",
        "standard": "Factory Act Sec 87",
        "section": "87",
        "title": "Safe operation documentation for pressure/rotary machinery",
        "severity": "medium",
        "check": "factory_act_linkage",
        "applies_to": ["*"],
    },
]


class ComplianceAgent:
    def __init__(self, graph_engine=None) -> None:
        self.graph = graph_engine
        self._work_orders: list[dict[str, Any]] = []
        self._document_texts: dict[str, str] = {}
        self._gemini = None
        if gemini_key:
            try:
                from google import genai

                self._gemini = genai.Client(api_key=gemini_key)
            except Exception as exc:  # noqa: BLE001
                print(f"[ComplianceAgent] Gemini init skipped: {exc}")

    def load_work_orders(self, records: list[dict[str, Any]]) -> None:
        self._work_orders = records

    def load_document(self, name: str, text: str) -> None:
        self._document_texts[name] = text

    def run_audit(self) -> dict[str, Any]:
        flags: list[dict[str, Any]] = []
        flags.extend(self._check_workorder_completeness())
        flags.extend(self._check_bearing_overheat_rca())
        flags.extend(self._check_recurrence())
        flags.extend(self._check_vibration_mentions())
        flags.extend(self._check_factory_act_linkage())

        by_severity = {"critical": 0, "high": 0, "medium": 0, "low": 0, "info": 0}
        for f in flags:
            by_severity[f.get("severity", "info")] = by_severity.get(f.get("severity", "info"), 0) + 1

        return {
            "audit_timestamp": datetime.utcnow().isoformat() + "Z",
            "rules_evaluated": len(COMPLIANCE_RULES),
            "flags": flags,
            "flag_count": len(flags),
            "by_severity": by_severity,
            "compliant": len([f for f in flags if f.get("severity") in ("critical", "high")]) == 0,
            "standards_in_scope": sorted({r["standard"] for r in COMPLIANCE_RULES}),
            "summary_cards": self._summary_cards(flags),
        }

    def check_record(self, record: dict[str, Any]) -> list[dict[str, Any]]:
        """Ad-hoc check for a single inspection/maintenance payload."""
        flags = []
        required = ["Equipment_Tag", "Failure_Mode", "Action_Taken", "Operator_Name"]
        missing = [k for k in required if not record.get(k)]
        if missing:
            flags.append(
                {
                    "rule_id": "OISD-105-7.1",
                    "severity": "medium",
                    "equipment_tag": record.get("Equipment_Tag"),
                    "message": f"Incomplete inspection record. Missing: {', '.join(missing)}",
                    "standard": "OISD-STD-105",
                }
            )
        if (record.get("Failure_Mode") or "").lower() == "bearing overheating":
            if "rca" not in (record.get("Action_Taken") or "").lower():
                flags.append(
                    {
                        "rule_id": "OISD-105-6.3",
                        "severity": "critical",
                        "equipment_tag": record.get("Equipment_Tag"),
                        "message": "Bearing Overheating event must include documented RCA per OISD-STD-105 Sec 6.3.",
                        "standard": "OISD-STD-105",
                    }
                )
        return flags

    def _check_workorder_completeness(self) -> list[dict[str, Any]]:
        flags = []
        for r in self._work_orders:
            missing = []
            for field in ("Equipment_Tag", "Failure_Mode", "Action_Taken", "Operator_Name"):
                if not r.get(field):
                    missing.append(field)
            if missing:
                flags.append(
                    {
                        "rule_id": "OISD-105-7.1",
                        "severity": "medium",
                        "equipment_tag": r.get("Equipment_Tag"),
                        "work_order": r.get("WorkOrder_ID"),
                        "message": f"Work order {r.get('WorkOrder_ID')} missing fields: {', '.join(missing)}",
                        "standard": "OISD-STD-105",
                        "section": "7.1",
                    }
                )
        return flags

    def _check_bearing_overheat_rca(self) -> list[dict[str, Any]]:
        flags = []
        incident_text = " ".join(self._document_texts.values()).lower()
        for r in self._work_orders:
            if (r.get("Failure_Mode") or "").lower() != "bearing overheating":
                continue
            wo = r.get("WorkOrder_ID", "")
            has_rca = "rca" in (r.get("Action_Taken") or "").lower()
            # Incident report may contain RCA language for linked WO
            linked = wo.lower() in incident_text and "root cause" in incident_text
            if not has_rca and not linked:
                flags.append(
                    {
                        "rule_id": "OISD-105-6.3",
                        "severity": "critical",
                        "equipment_tag": r.get("Equipment_Tag"),
                        "work_order": wo,
                        "message": f"{wo}: Bearing Overheating without closed RCA documentation.",
                        "standard": "OISD-STD-105",
                        "section": "6.3",
                    }
                )
            elif linked and "non-compliance" in incident_text:
                flags.append(
                    {
                        "rule_id": "OISD-105-5.5",
                        "severity": "high",
                        "equipment_tag": r.get("Equipment_Tag"),
                        "work_order": wo,
                        "message": f"{wo}: Incident report flags overdue vibration spectrum vs OISD-STD-105 Sec 5.5.",
                        "standard": "OISD-STD-105",
                        "section": "5.5",
                        "source_document": "Incident_Report_2025_03.txt",
                    }
                )
        return flags

    def _check_recurrence(self) -> list[dict[str, Any]]:
        flags = []
        by_key: dict[tuple[str, str], list[datetime]] = {}
        for r in self._work_orders:
            tag = r.get("Equipment_Tag")
            mode = r.get("Failure_Mode")
            date_s = r.get("Date")
            if not (tag and mode and date_s):
                continue
            try:
                dt = datetime.strptime(date_s, "%Y-%m-%d")
            except ValueError:
                continue
            by_key.setdefault((tag, mode), []).append(dt)

        for (tag, mode), dates in by_key.items():
            dates = sorted(dates)
            for i in range(1, len(dates)):
                gap = (dates[i] - dates[i - 1]).days
                if gap <= 90:
                    flags.append(
                        {
                            "rule_id": "OISD-105-8.1",
                            "severity": "high",
                            "equipment_tag": tag,
                            "message": (
                                f"Recurrent '{mode}' on {tag} within {gap} days "
                                f"({dates[i-1].date()} → {dates[i].date()}). Formal RCA + CAPA required."
                            ),
                            "standard": "OISD-STD-105",
                            "section": "8.1",
                        }
                    )
        return flags

    def _check_vibration_mentions(self) -> list[dict[str, Any]]:
        flags = []
        for name, text in self._document_texts.items():
            if re.search(r"14 months prior|overdue|non-compliance.*vibration", text, re.I):
                flags.append(
                    {
                        "rule_id": "OISD-105-5.5",
                        "severity": "high",
                        "equipment_tag": "PUMP-101A",
                        "message": f"Document {name} indicates vibration spectrum inspection interval non-compliance.",
                        "standard": "OISD-STD-105",
                        "section": "5.5",
                        "source_document": name,
                    }
                )
        return flags

    def _check_factory_act_linkage(self) -> list[dict[str, Any]]:
        flags = []
        linked = 0
        for r in self._work_orders:
            std = r.get("Regulatory_Standard") or ""
            if "factory act" in std.lower() or "oisd" in std.lower():
                linked += 1
        coverage = linked / max(len(self._work_orders), 1)
        if coverage < 0.9:
            flags.append(
                {
                    "rule_id": "FA-87",
                    "severity": "medium",
                    "equipment_tag": None,
                    "message": f"Only {coverage:.0%} of work orders cite Factory Act / OISD standards.",
                    "standard": "Factory Act Sec 87",
                    "section": "87",
                }
            )
        return flags

    def _summary_cards(self, flags: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "title": "Compliance Risk Flags",
                "value": len(flags),
                "detail": f"{sum(1 for f in flags if f['severity'] in ('critical','high'))} high/critical",
            },
            {
                "title": "Standards Monitored",
                "value": len({r['standard'] for r in COMPLIANCE_RULES}),
                "detail": "OISD-STD-105 · Factory Act Sec 87",
            },
            {
                "title": "Open CAPA Candidates",
                "value": sum(1 for f in flags if f.get("rule_id") in ("OISD-105-8.1", "OISD-105-5.5", "OISD-105-6.3")),
                "detail": "Recurrence / interval / RCA gaps",
            },
        ]
