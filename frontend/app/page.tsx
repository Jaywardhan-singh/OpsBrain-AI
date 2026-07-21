"use client";

import { useCallback, useEffect, useState } from "react";
import { Activity, BrainCircuit, Cpu, GitBranch, ShieldAlert, Wifi, WifiOff } from "lucide-react";
import DocumentUploader from "./components/DocumentUploader";
import KnowledgeGraphView from "./components/KnowledgeGraphView";
import ExpertCopilot from "./components/ExpertCopilot";
import CompliancePanel from "./components/CompliancePanel";
import { api, type Insights } from "@/lib/api";

export default function HomePage() {
  const [insights, setInsights] = useState<Insights | null>(null);
  const [online, setOnline] = useState(false);
  const [apis, setApis] = useState({ groq: false, gemini: false });
  const [focus, setFocus] = useState<string | null>(null);
  const [selected, setSelected] = useState<{ id: string; data: Record<string, unknown> } | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);

  const refresh = useCallback(async () => {
    try {
      const [health, data] = await Promise.all([api.health(), api.insights()]);
      setOnline(health.status === "ok");
      setApis({ groq: health.groq_configured, gemini: health.gemini_configured });
      setInsights(data);
    } catch {
      setOnline(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
    const id = setInterval(() => void refresh(), 20000);
    return () => clearInterval(id);
  }, [refresh, refreshKey]);

  function handleIngested() {
    setRefreshKey((k) => k + 1);
    void refresh();
  }

  function handleSelectNode(id: string, data: Record<string, unknown>) {
    setSelected({ id, data });
    if (data.type === "equipment" || String(id).match(/^(PUMP|VALVE|TURBINE|COMP|HX)-/i)) {
      setFocus(id);
    }
  }

  const metrics = [
    {
      label: "Equipment entities",
      value: insights?.equipment_entities ?? "—",
      icon: Cpu,
      tone: "text-signal-cyan",
    },
    {
      label: "Failure patterns",
      value: insights?.failure_patterns ?? "—",
      icon: Activity,
      tone: "text-signal-crimson",
    },
    {
      label: "Work orders linked",
      value: insights?.work_orders ?? "—",
      icon: GitBranch,
      tone: "text-ember-500",
    },
    {
      label: "Compliance flags",
      value: insights?.compliance_flags ?? "—",
      icon: ShieldAlert,
      tone: "text-ember-600",
    },
  ];

  return (
    <main className="min-h-screen bg-hero-wash bg-plant-grid bg-grid">
      <header className="border-b border-steel-300/50 bg-white/70 backdrop-blur-md">
        <div className="mx-auto flex max-w-[1600px] flex-wrap items-center justify-between gap-4 px-4 py-4 sm:px-6">
          <div className="flex items-center gap-3">
            <div className="relative flex h-11 w-11 items-center justify-center rounded-xl bg-steel-900 text-white shadow-lg shadow-steel-900/20">
              <BrainCircuit className="h-6 w-6" />
              <span className="live-dot absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full bg-signal-cyan" />
            </div>
            <div>
              <h1 className="font-display text-xl font-bold tracking-tight text-steel-950 sm:text-2xl">
                OpsBrain AI
              </h1>
              <p className="text-xs text-steel-600 sm:text-sm">Knowledge Intelligence Platform</p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 text-[11px]">
            <span
              className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 font-medium ${
                online
                  ? "border-signal-moss/30 bg-signal-moss/10 text-signal-moss"
                  : "border-signal-crimson/30 bg-signal-crimson/10 text-signal-crimson"
              }`}
            >
              {online ? <Wifi className="h-3 w-3" /> : <WifiOff className="h-3 w-3" />}
              {online ? "Backend live" : "Backend offline"}
            </span>
            <span className="rounded-full border border-steel-200 bg-white px-2.5 py-1 font-mono text-steel-600">
              Gemini {apis.gemini ? "on" : "off"}
            </span>
            <span className="rounded-full border border-steel-200 bg-white px-2.5 py-1 font-mono text-steel-600">
              Groq {apis.groq ? "on" : "off"}
            </span>
            {focus && (
              <button
                type="button"
                onClick={() => {
                  setFocus(null);
                  setSelected(null);
                }}
                className="rounded-full border border-signal-cyan/40 bg-signal-cyan/10 px-2.5 py-1 font-semibold text-signal-cyan"
              >
                Clear focus · {focus}
              </button>
            )}
          </div>
        </div>
      </header>

      <div className="mx-auto max-w-[1600px] space-y-4 px-4 py-4 sm:px-6 sm:py-6">
        <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {metrics.map((m) => (
            <div
              key={m.label}
              className="fade-up rounded-xl border border-steel-300/50 bg-white/80 px-4 py-3 shadow-sm backdrop-blur"
            >
              <div className="flex items-center justify-between">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-steel-500">{m.label}</span>
                <m.icon className={`h-4 w-4 ${m.tone}`} />
              </div>
              <div className="mt-1 font-display text-3xl font-bold text-steel-950">{m.value}</div>
              {insights && m.label === "Failure patterns" && insights.top_failure_patterns?.[0] && (
                <div className="mt-1 truncate text-[11px] text-steel-500">
                  Top: {insights.top_failure_patterns[0][0]} ({insights.top_failure_patterns[0][1]})
                </div>
              )}
              {insights && m.label === "Equipment entities" && (
                <div className="mt-1 text-[11px] text-steel-500">
                  Graph {insights.total_nodes} nodes · {insights.total_edges} edges
                </div>
              )}
            </div>
          ))}
        </section>

        <section className="grid gap-4 xl:grid-cols-12">
          <div className="space-y-4 xl:col-span-3">
            <DocumentUploader onIngested={handleIngested} />
            {selected && (
              <div className="fade-up rounded-xl border border-steel-300/60 bg-white/85 p-3">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-steel-500">Selected node</div>
                <div className="mt-1 font-display text-lg font-bold text-steel-900">{String(selected.data.label || selected.id)}</div>
                <div className="font-mono text-xs text-signal-cyan">{String(selected.data.type)}</div>
                <p className="mt-2 text-xs text-steel-600">
                  Click an equipment node to highlight maintenance history, OEM docs, and governing standards in the graph.
                </p>
              </div>
            )}
          </div>

          <div className="h-[520px] xl:col-span-5 xl:h-[640px]">
            <KnowledgeGraphView
              focus={focus}
              onSelectNode={handleSelectNode}
              refreshKey={refreshKey}
              onClearFocus={() => {
                setFocus(null);
                setSelected(null);
              }}
            />
          </div>

          <div className="h-[520px] xl:col-span-4 xl:h-[640px]">
            <ExpertCopilot />
          </div>
        </section>

        <section className="rounded-xl border border-steel-300/60 bg-white/70 p-4 shadow-sm backdrop-blur">
          <CompliancePanel refreshKey={refreshKey} focusEquipment={selected?.data.type === "equipment" ? selected.id : focus?.match(/^(PUMP|VALVE|TURBINE|COMP|HX)-/i) ? focus : null} />
        </section>

        {insights?.documents_indexed && (
          <footer className="pb-6 text-center text-[11px] text-steel-500">
            RAG backend: {insights.rag?.backend} · {insights.rag?.chunk_count} chunks · sources:{" "}
            {insights.documents_indexed.join(" · ")}
          </footer>
        )}
      </div>
    </main>
  );
}
