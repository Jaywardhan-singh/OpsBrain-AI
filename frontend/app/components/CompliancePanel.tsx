"use client";

import { useCallback, useEffect, useState } from "react";
import { api, type ComplianceAudit } from "@/lib/api";
import { AlertTriangle, ShieldCheck, Loader2, RefreshCw } from "lucide-react";

type Props = {
  refreshKey: number;
  focusEquipment?: string | null;
};

export default function CompliancePanel({ refreshKey, focusEquipment }: Props) {
  const [audit, setAudit] = useState<ComplianceAudit | null>(null);
  const [rca, setRca] = useState<Record<string, unknown> | null>(null);
  const [workOrders, setWorkOrders] = useState<Array<Record<string, string>>>([]);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [a, wo] = await Promise.all([
        api.complianceAudit(),
        api.workOrders(focusEquipment || undefined),
      ]);
      setAudit(a);
      setWorkOrders(wo.work_orders);
      if (focusEquipment) {
        const r = await api.rca(focusEquipment);
        setRca(r);
      } else {
        setRca(null);
      }
    } catch {
      setAudit(null);
    } finally {
      setLoading(false);
    }
  }, [focusEquipment]);

  useEffect(() => {
    void load();
  }, [load, refreshKey]);

  const severityColor = (s: string) => {
    if (s === "critical") return "text-signal-crimson bg-signal-crimson/10 border-signal-crimson/25";
    if (s === "high") return "text-ember-600 bg-ember-500/10 border-ember-500/25";
    if (s === "medium") return "text-steel-700 bg-steel-100 border-steel-200";
    return "text-steel-600 bg-steel-50 border-steel-200";
  };

  return (
    <div className="flex h-full flex-col gap-3 overflow-hidden">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-signal-moss" />
          <h3 className="font-display text-sm font-semibold text-steel-900">Maintenance & Compliance Insights</h3>
        </div>
        <button
          type="button"
          onClick={() => void load()}
          className="inline-flex items-center gap-1 rounded-md border border-steel-200 bg-white px-2 py-1 text-[11px] text-steel-600 hover:border-steel-400"
        >
          <RefreshCw className="h-3 w-3" /> Refresh
        </button>
      </div>

      {loading && (
        <div className="flex items-center gap-2 text-sm text-steel-500">
          <Loader2 className="h-4 w-4 animate-spin" /> Loading live audit…
        </div>
      )}

      {audit && (
        <>
          <div className="grid grid-cols-3 gap-2">
            {audit.summary_cards.map((c) => (
              <div key={c.title} className="rounded-lg border border-steel-200 bg-white/90 px-3 py-2.5">
                <div className="text-[10px] uppercase tracking-wider text-steel-500">{c.title}</div>
                <div className="font-display text-2xl font-bold text-steel-900">{c.value}</div>
                <div className="text-[11px] text-steel-500">{c.detail}</div>
              </div>
            ))}
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto rounded-xl border border-steel-300/60 bg-white/85 p-3">
            <div className="mb-2 flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-steel-500">
              <AlertTriangle className="h-3.5 w-3.5 text-ember-500" />
              Live compliance flags
            </div>
            <ul className="space-y-2">
              {audit.flags.map((f, i) => (
                <li key={`${f.rule_id}-${i}`} className={`rounded-lg border px-3 py-2 text-xs ${severityColor(f.severity)}`}>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono font-semibold uppercase">{f.severity}</span>
                    <span className="font-mono">{f.rule_id}</span>
                    {f.equipment_tag && <span className="rounded bg-white/60 px-1.5 py-0.5 font-semibold">{f.equipment_tag}</span>}
                  </div>
                  <p className="mt-1 leading-relaxed">{f.message}</p>
                  <div className="mt-1 font-mono text-[10px] opacity-80">
                    {f.standard}
                    {f.section ? ` §${f.section}` : ""}
                    {f.source_document ? ` · ${f.source_document}` : ""}
                  </div>
                </li>
              ))}
              {!audit.flags.length && (
                <li className="text-xs text-signal-moss">No open compliance gaps detected.</li>
              )}
            </ul>
          </div>
        </>
      )}

      {focusEquipment && rca && (
        <div className="rounded-xl border border-signal-cyan/30 bg-signal-cyan/5 p-3">
          <div className="text-xs font-semibold uppercase tracking-wide text-signal-cyan">
            RCA focus · {focusEquipment}
          </div>
          <div className="mt-1 flex flex-wrap gap-2 text-[11px]">
            <span className="rounded bg-white px-2 py-0.5 font-mono">risk {String(rca.risk_level)}</span>
            <span className="rounded bg-white px-2 py-0.5 font-mono">{String(rca.event_count)} events</span>
            <span className="rounded bg-white px-2 py-0.5 font-mono">{String(rca.total_downtime_hours)}h downtime</span>
          </div>
          {Array.isArray(rca.predictive_warnings) && (
            <ul className="mt-2 space-y-1">
              {(rca.predictive_warnings as Array<{ message: string }>).slice(0, 3).map((w, i) => (
                <li key={i} className="text-[12px] text-steel-700">
                  · {w.message}
                </li>
              ))}
            </ul>
          )}
          {typeof rca.gemini_insight === "string" && rca.gemini_insight && (
            <p className="mt-2 border-t border-signal-cyan/20 pt-2 text-[12px] leading-relaxed text-steel-700 whitespace-pre-wrap">
              {rca.gemini_insight}
            </p>
          )}
        </div>
      )}

      <div className="rounded-xl border border-steel-300/60 bg-white/85 p-3">
        <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-steel-500">
          Work orders {focusEquipment ? `· ${focusEquipment}` : ""} ({workOrders.length})
        </div>
        <div className="max-h-36 overflow-auto">
          <table className="w-full text-left text-[11px]">
            <thead className="text-steel-500">
              <tr>
                <th className="pb-1 font-medium">WO</th>
                <th className="pb-1 font-medium">Tag</th>
                <th className="pb-1 font-medium">Date</th>
                <th className="pb-1 font-medium">Failure</th>
              </tr>
            </thead>
            <tbody>
              {workOrders.slice(0, 12).map((r) => (
                <tr key={r.WorkOrder_ID} className="border-t border-steel-100">
                  <td className="py-1 font-mono">{r.WorkOrder_ID}</td>
                  <td className="py-1 font-semibold">{r.Equipment_Tag}</td>
                  <td className="py-1 font-mono text-steel-500">{r.Date}</td>
                  <td className="py-1">{r.Failure_Mode}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
