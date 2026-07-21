"""
Asset Knowledge Graph Constructor Engine
Builds multi-hop industrial entity relationships with NetworkX.
"""
from __future__ import annotations

import math
from collections import Counter
from typing import Any

import networkx as nx


NODE_COLORS = {
    "equipment": "#1aa6b7",
    "work_order": "#e8892d",
    "failure_mode": "#c44536",
    "standard": "#3d8b6e",
    "zone": "#5d7d9a",
    "component": "#64748b",
    "document": "#4a647f",
    "action": "#b45309",
}


class GraphEngine:
    """In-memory industrial Asset Knowledge Graph."""

    def __init__(self) -> None:
        self.graph = nx.MultiDiGraph()
        self._doc_index: dict[str, dict[str, Any]] = {}

    def reset(self) -> None:
        self.graph.clear()
        self._doc_index.clear()

    def upsert_node(self, node_id: str, node_type: str, **attrs: Any) -> None:
        if not node_id:
            return
        label = attrs.pop("label", node_id)
        if self.graph.has_node(node_id):
            self.graph.nodes[node_id].update({"type": node_type, "label": label, **attrs})
        else:
            self.graph.add_node(
                node_id,
                type=node_type,
                label=label,
                color=NODE_COLORS.get(node_type, "#94A3B8"),
                **attrs,
            )

    def add_edge(self, source: str, target: str, relation: str, **attrs: Any) -> None:
        if not source or not target or source == target:
            return
        if not self.graph.has_node(source) or not self.graph.has_node(target):
            return
        for u, v, data in self.graph.out_edges(source, data=True):
            if v == target and data.get("relation") == relation:
                return
        self.graph.add_edge(source, target, relation=relation, label=relation, **attrs)

    def ingest_entities(self, entities: dict[str, Any]) -> dict[str, int]:
        """Materialize extracted entities into graph nodes/edges."""
        source = entities.get("source", "unknown")
        self.upsert_node(f"DOC::{source}", "document", label=source, summary=entities.get("summary", ""))

        equipment_tags = list(entities.get("equipment_tags", []) or [])

        for tag in equipment_tags:
            self.upsert_node(tag, "equipment", label=tag)
            self.add_edge(tag, f"DOC::{source}", "DOCUMENTED_IN")

        for zone in entities.get("zones", []):
            self.upsert_node(zone, "zone", label=zone)
            for tag in equipment_tags:
                self.add_edge(tag, zone, "LOCATED_IN")

        for std in entities.get("regulatory_standards", []):
            sid = std.replace(" ", "_")
            self.upsert_node(sid, "standard", label=std)
            for tag in equipment_tags:
                self.add_edge(tag, sid, "GOVERNED_BY")

        # Only attach failure modes / components from document text to primary equipment
        # (avoid fully-connected clutter when many tags appear in one doc)
        primary_tags = equipment_tags[:3] if len(equipment_tags) > 3 else equipment_tags

        for fm in entities.get("failure_modes", []):
            fid = f"FM::{fm}"
            self.upsert_node(fid, "failure_mode", label=fm)
            for tag in primary_tags:
                self.add_edge(tag, fid, "EXHIBITED")

        for comp in entities.get("components", [])[:8]:
            cid = f"COMP::{comp}"
            self.upsert_node(cid, "component", label=comp)
            for tag in primary_tags:
                self.add_edge(tag, cid, "HAS_COMPONENT")

        # Skip bulk action nodes in the live graph — they clutter the UI.
        # Actions remain available via work-order Action_Taken fields / RAG.

        for wo in entities.get("work_orders", []):
            if isinstance(wo, str):
                wo = {"id": wo}
            wid = wo.get("id")
            if not wid:
                continue
            self.upsert_node(
                wid,
                "work_order",
                label=wid,
                date=wo.get("date"),
                operator=wo.get("operator"),
                downtime_hours=wo.get("downtime_hours"),
                action_taken=wo.get("action_taken"),
            )
            eq = wo.get("equipment_tag")
            if eq:
                self.upsert_node(eq, "equipment", label=eq)
                self.add_edge(eq, wid, "HAS_MAINTENANCE_LOG")
            if wo.get("zone"):
                self.upsert_node(wo["zone"], "zone", label=wo["zone"])
                if eq:
                    self.add_edge(eq, wo["zone"], "LOCATED_IN")
            if wo.get("failure_mode"):
                fid = f"FM::{wo['failure_mode']}"
                self.upsert_node(fid, "failure_mode", label=wo["failure_mode"])
                self.add_edge(wid, fid, "FAILED_DUE_TO")
                if eq:
                    self.add_edge(eq, fid, "EXHIBITED")
            if wo.get("standard"):
                sid = wo["standard"].replace(" ", "_")
                self.upsert_node(sid, "standard", label=wo["standard"])
                self.add_edge(wid, sid, "COMPLIES_WITH")
                if eq:
                    self.add_edge(eq, sid, "GOVERNED_BY")
            if wo.get("component"):
                cid = f"COMP::{wo['component']}"
                self.upsert_node(cid, "component", label=wo["component"])
                self.add_edge(wid, cid, "AFFECTED_COMPONENT")
            self.add_edge(wid, f"DOC::{source}", "RECORDED_IN")

        return {
            "nodes": self.graph.number_of_nodes(),
            "edges": self.graph.number_of_edges(),
        }

    def to_frontend_payload(
        self,
        focus: str | None = None,
        mode: str = "auto",
        include_types: list[str] | None = None,
        max_work_orders: int = 5,
    ) -> dict[str, Any]:
        """
        Clean React Flow payload.
        - overview: equipment + zones + standards (plant map)
        - focus: capped 1-hop neighborhood around a node
        - auto: overview when no focus, else focus
        """
        if mode == "auto":
            mode = "focus" if focus and self.graph.has_node(focus) else "overview"

        if mode == "overview":
            allowed = set(include_types or ["equipment", "zone", "standard"])
            allowed_relations = {"LOCATED_IN", "GOVERNED_BY"}
            include_ids = {
                n for n, d in self.graph.nodes(data=True) if d.get("type") in allowed
            }
        else:
            if not focus or not self.graph.has_node(focus):
                return self.to_frontend_payload(focus=None, mode="overview", include_types=include_types)

            allowed = set(
                include_types
                or ["equipment", "work_order", "failure_mode", "standard", "zone", "component"]
            )
            allowed -= {"action", "document"}

            include_ids = {focus}
            for nbr in list(self.graph.successors(focus)) + list(self.graph.predecessors(focus)):
                if self.graph.nodes[nbr].get("type") in allowed:
                    include_ids.add(nbr)

            wo_ids = sorted(
                [n for n in include_ids if self.graph.nodes[n].get("type") == "work_order"],
                reverse=True,
            )
            if len(wo_ids) > max_work_orders:
                include_ids -= set(wo_ids[max_work_orders:])

            comp_ids = sorted(
                [n for n in include_ids if self.graph.nodes[n].get("type") == "component"]
            )
            if len(comp_ids) > 4:
                include_ids -= set(comp_ids[4:])

            fm_ids = sorted(
                [n for n in include_ids if self.graph.nodes[n].get("type") == "failure_mode"]
            )
            if len(fm_ids) > 5:
                include_ids -= set(fm_ids[5:])

            allowed_relations = {
                "HAS_MAINTENANCE_LOG",
                "FAILED_DUE_TO",
                "LOCATED_IN",
                "GOVERNED_BY",
                "HAS_COMPONENT",
                "COMPLIES_WITH",
                "AFFECTED_COMPONENT",
                "EXHIBITED",
            }

        edge_pairs: list[tuple[str, str, str]] = []
        seen_edge: set[tuple[str, str, str]] = set()
        for u, v, data in self.graph.edges(data=True):
            if u not in include_ids or v not in include_ids:
                continue
            rel = data.get("relation", "")
            if rel not in allowed_relations:
                continue
            key = (u, v, rel)
            if key in seen_edge:
                continue
            seen_edge.add(key)
            edge_pairs.append((u, v, rel))

        positions = self._layout_positions(
            include_ids, focus=focus if mode == "focus" else None, mode=mode
        )

        nodes = []
        for node_id in sorted(
            include_ids, key=lambda n: (str(self.graph.nodes[n].get("type", "")), n)
        ):
            data = dict(self.graph.nodes[node_id])
            ntype = data.get("type", "unknown")
            is_focus = bool(focus and node_id == focus)
            nodes.append(
                {
                    "id": node_id,
                    "data": {
                        "label": data.get("label", node_id),
                        "type": ntype,
                        "highlighted": is_focus,
                        "isFocus": is_focus,
                        **{
                            k: v
                            for k, v in data.items()
                            if k not in {"label", "type", "color"} and isinstance(v, (str, int, float, bool, type(None)))
                        },
                    },
                    "position": positions.get(node_id, {"x": 0, "y": 0}),
                    "type": "assetNode",
                }
            )

        edges = []
        for i, (u, v, rel) in enumerate(edge_pairs):
            edges.append(
                {
                    "id": f"e{i}-{u}-{v}-{rel}",
                    "source": u,
                    "target": v,
                    "label": self._short_relation(rel) if mode == "focus" else "",
                    "data": {"relation": rel, "fullLabel": rel},
                    "animated": bool(focus and (u == focus or v == focus) and mode == "focus"),
                }
            )

        return {
            "nodes": nodes,
            "edges": edges,
            "stats": self.stats(),
            "view": {
                "mode": mode,
                "focus": focus,
                "visible_nodes": len(nodes),
                "visible_edges": len(edges),
            },
            "focus": focus,
        }

    @staticmethod
    def _short_relation(rel: str) -> str:
        mapping = {
            "HAS_MAINTENANCE_LOG": "maint",
            "FAILED_DUE_TO": "failed",
            "LOCATED_IN": "zone",
            "GOVERNED_BY": "std",
            "HAS_COMPONENT": "part",
            "COMPLIES_WITH": "std",
            "AFFECTED_COMPONENT": "part",
            "EXHIBITED": "mode",
        }
        return mapping.get(rel, rel.replace("_", " ").lower()[:8])

    def _layout_positions(
        self,
        include_ids: set[str],
        focus: str | None,
        mode: str,
    ) -> dict[str, dict[str, float]]:
        positions: dict[str, dict[str, float]] = {}
        by_type: dict[str, list[str]] = {}
        for nid in include_ids:
            ntype = str(self.graph.nodes[nid].get("type", "unknown"))
            by_type.setdefault(ntype, []).append(nid)
        for t in by_type:
            by_type[t] = sorted(by_type[t])

        if mode == "overview":
            equipment = by_type.get("equipment", [])
            zones = by_type.get("zone", [])
            standards = by_type.get("standard", [])
            cols = min(3, max(1, math.ceil(math.sqrt(max(len(equipment), 1)))))

            for i, nid in enumerate(equipment):
                col, row = i % cols, i // cols
                positions[nid] = {"x": col * 220.0, "y": row * 130.0}
            for i, nid in enumerate(zones):
                positions[nid] = {"x": -300.0, "y": i * 120.0}
            for i, nid in enumerate(standards):
                positions[nid] = {"x": cols * 220.0 + 100.0, "y": i * 120.0}
            return positions

        if focus and focus in include_ids:
            positions[focus] = {"x": 0.0, "y": 0.0}
            rings = [
                ("zone", 200.0),
                ("standard", 200.0),
                ("failure_mode", 270.0),
                ("work_order", 340.0),
                ("component", 400.0),
                ("equipment", 250.0),
            ]
            angle_cursor = -math.pi / 2
            for ntype, radius in rings:
                group = [n for n in by_type.get(ntype, []) if n != focus]
                if not group:
                    continue
                span = min(math.pi * 1.35, 0.5 * len(group) + 0.7)
                for i, nid in enumerate(group):
                    t = i / max(len(group) - 1, 1)
                    angle = angle_cursor + t * span - span / 2
                    positions[nid] = {
                        "x": math.cos(angle) * radius,
                        "y": math.sin(angle) * radius,
                    }
                angle_cursor += span / 2 + 0.5

            for i, nid in enumerate([n for n in include_ids if n not in positions]):
                angle = (2 * math.pi * i) / max(len(include_ids), 1)
                positions[nid] = {"x": math.cos(angle) * 300, "y": math.sin(angle) * 300}
            return positions

        type_x = {
            "equipment": 0.0,
            "zone": -280.0,
            "standard": 280.0,
            "failure_mode": -140.0,
            "work_order": 140.0,
            "component": 320.0,
        }
        for ntype, ids in by_type.items():
            ox = type_x.get(ntype, 0.0)
            for i, nid in enumerate(ids):
                positions[nid] = {"x": ox, "y": float(i * 110)}
        return positions

    def get_neighborhood(self, node_id: str, depth: int = 1) -> dict[str, Any]:
        if not self.graph.has_node(node_id):
            return {"error": f"Node {node_id} not found", "nodes": [], "edges": []}
        return self.to_frontend_payload(focus=node_id, mode="focus")

    def related_context(self, query_terms: list[str]) -> list[dict[str, Any]]:
        """Collect graph facts matching query terms for RAG fusion."""
        facts: list[dict[str, Any]] = []
        lowered = [t.lower() for t in query_terms if t]
        for u, v, data in self.graph.edges(data=True):
            u_label = str(self.graph.nodes[u].get("label", u))
            v_label = str(self.graph.nodes[v].get("label", v))
            relation = data.get("relation", "")
            blob = f"{u_label} {relation} {v_label}".lower()
            if any(term in blob or term in u.lower() or term in v.lower() for term in lowered):
                facts.append(
                    {
                        "source": u,
                        "relation": relation,
                        "target": v,
                        "source_label": u_label,
                        "target_label": v_label,
                        "source_type": self.graph.nodes[u].get("type"),
                        "target_type": self.graph.nodes[v].get("type"),
                    }
                )
        return facts[:40]

    def stats(self) -> dict[str, Any]:
        by_type: Counter[str] = Counter()
        for _, data in self.graph.nodes(data=True):
            by_type[data.get("type", "unknown")] += 1
        failure_modes = [
            data.get("label")
            for _, data in self.graph.nodes(data=True)
            if data.get("type") == "failure_mode"
        ]
        return {
            "total_nodes": self.graph.number_of_nodes(),
            "total_edges": self.graph.number_of_edges(),
            "by_type": dict(by_type),
            "equipment_count": by_type.get("equipment", 0),
            "work_order_count": by_type.get("work_order", 0),
            "failure_pattern_count": by_type.get("failure_mode", 0),
            "standard_count": by_type.get("standard", 0),
            "failure_modes": failure_modes,
        }

    def list_equipment(self) -> list[dict[str, Any]]:
        result = []
        for node_id, data in self.graph.nodes(data=True):
            if data.get("type") == "equipment":
                neighbors = list(self.graph.successors(node_id))
                result.append(
                    {
                        "id": node_id,
                        "label": data.get("label", node_id),
                        "connections": len(neighbors),
                        "related": neighbors[:12],
                    }
                )
        return sorted(result, key=lambda x: x["id"])
