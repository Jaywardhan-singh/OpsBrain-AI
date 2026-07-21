"""
Maintenance Intelligence & Root Cause Analysis (RCA) Predictor
Uses Gemini reasoning over historical maintenance records.
"""
from __future__ import annotations

import json
import os
from collections import Counter, defaultdict
from typing import Any

from dotenv import load_dotenv

load_dotenv()

gemini_key = os.getenv("GEMINI_API_KEY")


class RCAAgent:
    def __init__(self, graph_engine=None) -> None:
        self.graph = graph_engine
        self._gemini = None
        self._work_orders: list[dict[str, Any]] = []
        if gemini_key:
            try:
                from google import genai

                self._gemini = genai.Client(api_key=gemini_key)
            except Exception as exc:  # noqa: BLE001
                print(f"[RCAAgent] Gemini init skipped: {exc}")

    def load_work_orders(self, records: list[dict[str, Any]]) -> None:
        self._work_orders = records

    def analyze_equipment(self, equipment_tag: str) -> dict[str, Any]:
        tag = equipment_tag.upper()
        history = [
            r for r in self._work_orders if (r.get("Equipment_Tag") or r.get("equipment_tag") or "").upper() == tag
        ]
        if not history and self.graph:
            # Build from graph work-order nodes linked to equipment
            for _, v, data in self.graph.graph.out_edges(tag, data=True):
                if data.get("relation") == "HAS_MAINTENANCE_LOG":
                    node = self.graph.graph.nodes[v]
                    history.append(
                        {
                            "WorkOrder_ID": v,
                            "Equipment_Tag": tag,
                            "Date": node.get("date"),
                            "Failure_Mode": self._failure_for_wo(v),
                            "Action_Taken": node.get("action_taken"),
                            "Operator_Name": node.get("operator"),
                            "Downtime_Hours": node.get("downtime_hours"),
                        }
                    )

        failure_counts = Counter(
            (r.get("Failure_Mode") or r.get("failure_mode") or "Unknown") for r in history
        )
        total_downtime = 0.0
        for r in history:
            try:
                total_downtime += float(r.get("Downtime_Hours") or r.get("downtime_hours") or 0)
            except ValueError:
                pass

        warnings = self._predictive_warnings(tag, history, failure_counts)
        rca_steps = self._rca_steps(tag, failure_counts)
        gemini_insight = self._gemini_reason(tag, history, failure_counts) if history else None

        return {
            "equipment_tag": tag,
            "event_count": len(history),
            "failure_distribution": dict(failure_counts),
            "total_downtime_hours": total_downtime,
            "recent_events": sorted(
                history,
                key=lambda r: r.get("Date") or r.get("date") or "",
                reverse=True,
            )[:8],
            "predictive_warnings": warnings,
            "rca_steps": rca_steps,
            "gemini_insight": gemini_insight,
            "risk_level": self._risk_level(failure_counts, len(history), total_downtime),
        }

    def plant_overview(self) -> dict[str, Any]:
        by_tag: dict[str, list] = defaultdict(list)
        for r in self._work_orders:
            tag = r.get("Equipment_Tag") or r.get("equipment_tag")
            if tag:
                by_tag[tag].append(r)

        top_failures = Counter(
            r.get("Failure_Mode") or r.get("failure_mode") or "Unknown" for r in self._work_orders
        )
        equipment_risks = []
        for tag in sorted(by_tag.keys()):
            analysis = self.analyze_equipment(tag)
            equipment_risks.append(
                {
                    "equipment_tag": tag,
                    "risk_level": analysis["risk_level"],
                    "event_count": analysis["event_count"],
                    "top_failure": next(iter(analysis["failure_distribution"]), None),
                    "warnings": analysis["predictive_warnings"][:2],
                }
            )

        return {
            "total_work_orders": len(self._work_orders),
            "equipment_tracked": len(by_tag),
            "top_failure_patterns": top_failures.most_common(8),
            "equipment_risks": equipment_risks,
            "high_risk_assets": [e for e in equipment_risks if e["risk_level"] in ("High", "Critical")],
        }

    def _failure_for_wo(self, wo_id: str) -> str | None:
        if not self.graph:
            return None
        for _, v, data in self.graph.graph.out_edges(wo_id, data=True):
            if data.get("relation") == "FAILED_DUE_TO":
                return self.graph.graph.nodes[v].get("label")
        return None

    def _predictive_warnings(
        self, tag: str, history: list[dict], failure_counts: Counter
    ) -> list[dict[str, str]]:
        warnings: list[dict[str, str]] = []
        if failure_counts.get("Bearing Overheating", 0) >= 1:
            warnings.append(
                {
                    "severity": "high",
                    "message": f"{tag}: Bearing Overheating history present — verify oil level, contamination, and alignment after seal jobs.",
                }
            )
        if failure_counts.get("Seal Leakage", 0) >= 2:
            warnings.append(
                {
                    "severity": "medium",
                    "message": f"{tag}: Recurrent Seal Leakage (≥2) — inspect flush plan and shaft sleeve wear per OEM.",
                }
            )
        if len(history) >= 4:
            warnings.append(
                {
                    "severity": "medium",
                    "message": f"{tag}: Elevated maintenance frequency ({len(history)} events) — schedule reliability review.",
                }
            )
        # Recurrence within dataset heuristic
        dates = sorted(r.get("Date") or r.get("date") or "" for r in history)
        if len(dates) >= 2 and dates[-1] and dates[-2]:
            warnings.append(
                {
                    "severity": "info",
                    "message": f"{tag}: Latest events {dates[-2]} → {dates[-1]} — check 90-day recurrence rule (OISD-STD-105 Sec 8.1).",
                }
            )
        if not warnings:
            warnings.append(
                {
                    "severity": "info",
                    "message": f"{tag}: No critical predictive flags from current history.",
                }
            )
        return warnings

    def _rca_steps(self, tag: str, failure_counts: Counter) -> list[str]:
        top = failure_counts.most_common(1)
        mode = top[0][0] if top else "Unknown"
        steps = [
            f"Define problem statement for {tag} focusing on Failure_Mode: {mode}.",
            "Collect sensor trends (temp, vibration, current) ±72h around each event.",
            "Map prior work orders and parts replaced onto the Asset Knowledge Graph.",
            "Apply 5-Why / fishbone across Man, Machine, Method, Material, Environment.",
            "Validate hypothesized root cause against OEM limits and OISD-STD-105 thresholds.",
            "Issue CAPA with owner, due date, and effectiveness check at next PM.",
        ]
        if mode == "Bearing Overheating":
            steps.insert(3, "Test lubricant sample (water %, ISO particle code) and inspect breather/seal integrity.")
        if mode == "Seal Leakage":
            steps.insert(3, "Measure gland drip rate, flush ΔT, and shaft sleeve groove depth vs OEM 0.05 mm limit.")
        return steps

    def _risk_level(self, failure_counts: Counter, events: int, downtime: float) -> str:
        score = events + failure_counts.get("Bearing Overheating", 0) * 2 + downtime / 5
        if score >= 10:
            return "Critical"
        if score >= 6:
            return "High"
        if score >= 3:
            return "Medium"
        return "Low"

    def _gemini_reason(self, tag: str, history: list[dict], failure_counts: Counter) -> str | None:
        if not self._gemini:
            return None
        payload = {
            "equipment_tag": tag,
            "failure_distribution": dict(failure_counts),
            "recent_events": history[:8],
        }
        prompt = f"""You are a senior reliability engineer performing RCA for industrial rotary equipment.
Given this maintenance history JSON, provide:
1) Most probable root cause hypotheses (max 3)
2) Immediate predictive maintenance actions
3) One OISD-STD-105 aligned control to prevent recurrence
Keep under 220 words.

DATA:
{json.dumps(payload, indent=2)}
"""
        try:
            response = self._gemini.models.generate_content(
                model="gemini-2.0-flash",
                contents=prompt,
            )
            return (response.text or "").strip()
        except Exception as exc:  # noqa: BLE001
            print(f"[RCAAgent] Gemini reason failed: {exc}")
            return None
