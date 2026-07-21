"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ReactFlow,
  Background,
  Controls,
  MiniMap,
  Handle,
  Position,
  MarkerType,
  useReactFlow,
  ReactFlowProvider,
  type NodeProps,
  type Node,
  type Edge,
} from "reactflow";
import "reactflow/dist/style.css";
import { api, type GraphPayload } from "@/lib/api";
import { Loader2, Network, Focus, LayoutGrid } from "lucide-react";

const TYPE_COLORS: Record<string, string> = {
  equipment: "#1aa6b7",
  work_order: "#e8892d",
  failure_mode: "#c44536",
  standard: "#3d8b6e",
  zone: "#5d7d9a",
  component: "#64748b",
};

const TYPE_LABELS: Record<string, string> = {
  equipment: "Equipment",
  work_order: "Work order",
  failure_mode: "Failure",
  standard: "Standard",
  zone: "Zone",
  component: "Component",
};

function AssetNode({ data, selected }: NodeProps) {
  const type = String(data.type || "unknown");
  const color = TYPE_COLORS[type] || "#94a3b8";
  const isFocus = Boolean(data.isFocus);
  const label = String(data.label || "");
  const short =
    type === "failure_mode" && label.length > 22
      ? `${label.slice(0, 20)}…`
      : type === "work_order"
        ? label
        : label.length > 26
          ? `${label.slice(0, 24)}…`
          : label;

  return (
    <div
      className="rounded-lg px-3 py-2 text-white shadow-sm transition-shadow"
      style={{
        background: color,
        minWidth: type === "equipment" ? 148 : 120,
        maxWidth: 168,
        boxShadow: isFocus || selected ? `0 0 0 3px ${color}55, 0 8px 20px rgba(31,40,51,0.18)` : "0 2px 8px rgba(31,40,51,0.12)",
        outline: isFocus ? "2px solid #1f2833" : "none",
      }}
      title={label}
    >
      <Handle type="target" position={Position.Top} className="!bg-white/90 !w-1.5 !h-1.5 !border-0" />
      <div className="text-[9px] uppercase tracking-[0.16em] opacity-75 font-medium">
        {TYPE_LABELS[type] || type}
      </div>
      <div className="font-display text-[12.5px] font-semibold leading-snug mt-0.5">{short}</div>
      <Handle type="source" position={Position.Bottom} className="!bg-white/90 !w-1.5 !h-1.5 !border-0" />
    </div>
  );
}

const nodeTypes = { assetNode: AssetNode };

function FitViewOnChange({ nodeCount }: { nodeCount: number }) {
  const { fitView } = useReactFlow();
  useEffect(() => {
    const t = setTimeout(() => fitView({ padding: 0.28, duration: 280 }), 40);
    return () => clearTimeout(t);
  }, [nodeCount, fitView]);
  return null;
}

type Props = {
  focus: string | null;
  onSelectNode: (id: string, data: Record<string, unknown>) => void;
  refreshKey: number;
  onClearFocus?: () => void;
};

function KnowledgeGraphInner({ focus, onSelectNode, refreshKey, onClearFocus }: Props) {
  const [payload, setPayload] = useState<GraphPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [equipmentList, setEquipmentList] = useState<Array<{ id: string; label: string }>>([]);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const mode = focus ? "focus" : "overview";
      const [data, eq] = await Promise.all([api.graph(focus, mode), api.graphEquipment()]);
      setPayload(data);
      if (eq.equipment?.length) {
        setEquipmentList(eq.equipment.map((e) => ({ id: e.id, label: e.label })));
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load graph");
    } finally {
      setLoading(false);
    }
  }, [focus]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const nodes: Node[] = useMemo(() => {
    if (!payload) return [];
    return payload.nodes.map((n) => ({
      id: n.id,
      type: "assetNode",
      position: n.position,
      data: n.data,
      draggable: true,
    }));
  }, [payload]);

  const edges: Edge[] = useMemo(() => {
    if (!payload) return [];
    return payload.edges.map((e) => {
      const isFocusEdge = Boolean(e.animated);
      return {
        id: e.id,
        source: e.source,
        target: e.target,
        label: e.label || undefined,
        animated: false,
        markerEnd: {
          type: MarkerType.ArrowClosed,
          width: 14,
          height: 14,
          color: isFocusEdge ? "#1aa6b7" : "#a7bccf",
        },
        style: {
          stroke: isFocusEdge ? "#1aa6b7" : "#c5d3df",
          strokeWidth: isFocusEdge ? 2 : 1.25,
        },
        labelStyle: { fill: "#5d7d9a", fontSize: 9, fontWeight: 600 },
        labelBgStyle: { fill: "#f4f7f9", fillOpacity: 0.92 },
        labelBgPadding: [3, 5] as [number, number],
      };
    });
  }, [payload]);

  const viewMode = (payload as GraphPayload & { view?: { mode?: string; visible_nodes?: number; visible_edges?: number } })?.view?.mode || (focus ? "focus" : "overview");
  const visibleNodes = (payload as GraphPayload & { view?: { visible_nodes?: number } })?.view?.visible_nodes ?? nodes.length;
  const visibleEdges = (payload as GraphPayload & { view?: { visible_edges?: number } })?.view?.visible_edges ?? edges.length;

  return (
    <div className="relative h-full w-full overflow-hidden rounded-xl border border-steel-300/60 bg-[#f3f7fa]">
      <div className="absolute left-3 right-3 top-3 z-10 flex flex-wrap items-center gap-2">
        <div className="flex items-center gap-2 rounded-lg bg-white/95 px-3 py-1.5 text-xs font-medium text-steel-700 shadow-sm border border-steel-200/80">
          <Network className="h-3.5 w-3.5 text-signal-cyan" />
          <span className="font-display font-semibold">Asset Knowledge Graph</span>
          <span className="font-mono text-steel-500">
            {visibleNodes} nodes · {visibleEdges} links
          </span>
        </div>

        <div className="flex items-center gap-1 rounded-lg bg-white/95 p-1 shadow-sm border border-steel-200/80">
          <button
            type="button"
            onClick={() => onClearFocus?.()}
            className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-[11px] font-semibold transition-colors ${
              viewMode === "overview" ? "bg-steel-900 text-white" : "text-steel-600 hover:bg-steel-100"
            }`}
          >
            <LayoutGrid className="h-3 w-3" />
            Overview
          </button>
          <span
            className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-[11px] font-semibold ${
              viewMode === "focus" ? "bg-signal-cyan/15 text-signal-cyan" : "text-steel-400"
            }`}
          >
            <Focus className="h-3 w-3" />
            {focus ? `Focus · ${focus}` : "Click equipment to focus"}
          </span>
        </div>

        <select
          className="rounded-lg border border-steel-200/80 bg-white/95 px-2.5 py-1.5 text-[11px] font-medium text-steel-700 shadow-sm outline-none"
          value={focus && equipmentList.some((e) => e.id === focus) ? focus : ""}
          onChange={(e) => {
            const id = e.target.value;
            if (!id) {
              onClearFocus?.();
              return;
            }
            onSelectNode(id, { label: id, type: "equipment", isFocus: true });
          }}
        >
          <option value="">Jump to equipment…</option>
          {equipmentList.map((e) => (
            <option key={e.id} value={e.id}>
              {e.label}
            </option>
          ))}
        </select>
      </div>

      {loading && (
        <div className="absolute inset-0 z-20 flex items-center justify-center bg-[#f3f7fa]/75 backdrop-blur-sm">
          <Loader2 className="h-7 w-7 animate-spin text-signal-cyan" />
        </div>
      )}

      {error && (
        <div className="absolute inset-0 z-20 flex items-center justify-center p-6 text-center text-sm text-signal-crimson">
          {error}
        </div>
      )}

      {!loading && !error && (
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          fitView
          fitViewOptions={{ padding: 0.28 }}
          minZoom={0.35}
          maxZoom={1.5}
          nodesConnectable={false}
          edgesUpdatable={false}
          onNodeClick={(_, node) => onSelectNode(node.id, node.data as Record<string, unknown>)}
          proOptions={{ hideAttribution: true }}
          className="pt-14"
        >
          <FitViewOnChange nodeCount={nodes.length} />
          <Background color="#c9d6e2" gap={24} size={1} />
          <MiniMap
            nodeColor={(n) => TYPE_COLORS[String(n.data?.type)] || "#94a3b8"}
            maskColor="rgba(243,247,250,0.82)"
            className="!bg-white/95 !border-steel-200 !rounded-lg"
            pannable
            zoomable
          />
          <Controls className="!bg-white/95 !border-steel-200 !shadow-sm !rounded-lg" showInteractive={false} />
        </ReactFlow>
      )}

      <div className="pointer-events-none absolute bottom-3 left-3 z-10 flex flex-wrap gap-1.5">
        {Object.entries(TYPE_COLORS).map(([type, color]) => (
          <span
            key={type}
            className="inline-flex items-center gap-1.5 rounded-md bg-white/95 px-2 py-1 text-[10px] font-medium text-steel-600 border border-steel-200/70"
          >
            <span className="h-2 w-2 rounded-full" style={{ background: color }} />
            {TYPE_LABELS[type]}
          </span>
        ))}
      </div>

      {!focus && !loading && (
        <div className="pointer-events-none absolute bottom-3 right-3 z-10 max-w-[200px] rounded-lg bg-white/95 px-3 py-2 text-[11px] leading-relaxed text-steel-600 border border-steel-200/70 shadow-sm">
          Plant overview — click an equipment tag to open its maintenance & compliance neighborhood.
        </div>
      )}
    </div>
  );
}

export default function KnowledgeGraphView(props: Props) {
  return (
    <ReactFlowProvider>
      <KnowledgeGraphInner {...props} />
    </ReactFlowProvider>
  );
}
