"use client";

import { FormEvent, useRef, useState } from "react";
import { api, type ChatResponse } from "@/lib/api";
import { Bot, Link2, Loader2, Send, Sparkles, FileText, ClipboardList } from "lucide-react";

type Message = {
  role: "user" | "assistant";
  content: string;
  meta?: ChatResponse & { matched_work_orders?: Array<Record<string, string>> };
};

const SUGGESTIONS = [
  "How many downtime hours did VALVE-V203 have and who was the operator?",
  "What caused the recent failure on PUMP-101A?",
  "What is the OISD-STD-105 seal replacement procedure for PUMP-101A?",
];

export default function ExpertCopilot() {
  const [messages, setMessages] = useState<Message[]>([
    {
      role: "assistant",
      content:
        "OpsBrain Field Engineer Copilot online. Ask any plant question — answers are generated from live work orders, the knowledge graph, and indexed documents for your exact query.",
    },
  ]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  async function send(text: string) {
    const q = text.trim();
    if (!q || loading) return;
    setInput("");
    setMessages((m) => [...m, { role: "user", content: q }]);
    setLoading(true);
    try {
      const res = await api.chat(q);
      setMessages((m) => [
        ...m,
        {
          role: "assistant",
          content: res.answer,
          meta: res as Message["meta"],
        },
      ]);
    } catch (err) {
      setMessages((m) => [
        ...m,
        {
          role: "assistant",
          content: `Copilot error: ${err instanceof Error ? err.message : "request failed"}. Is the backend running on :8001?`,
        },
      ]);
    } finally {
      setLoading(false);
      setTimeout(() => bottomRef.current?.scrollIntoView({ behavior: "smooth" }), 50);
    }
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void send(input);
  }

  return (
    <div className="flex h-full flex-col overflow-hidden rounded-xl border border-steel-300/60 bg-white/85 shadow-sm backdrop-blur">
      <div className="flex items-center justify-between border-b border-steel-200 px-4 py-3">
        <div className="flex items-center gap-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-md bg-signal-cyan/15 text-signal-cyan">
            <Bot className="h-4 w-4" />
          </div>
          <div>
            <div className="font-display text-sm font-semibold text-steel-900">Field Engineer Expert Copilot</div>
            <div className="text-[11px] text-steel-500">Live Graph-RAG · answers match your question</div>
          </div>
        </div>
        <Sparkles className="h-4 w-4 text-ember-500" />
      </div>

      <div className="flex-1 space-y-3 overflow-y-auto px-4 py-3">
        {messages.map((msg, i) => (
          <div key={i} className={`fade-up flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}>
            <div
              className={`max-w-[92%] rounded-lg px-3.5 py-2.5 text-sm leading-relaxed ${
                msg.role === "user"
                  ? "bg-steel-800 text-white"
                  : "bg-steel-100/90 text-steel-900 border border-steel-200/80"
              }`}
            >
              <div className="whitespace-pre-wrap">{msg.content}</div>
              {msg.meta && (
                <div className="mt-3 space-y-2 border-t border-steel-200/80 pt-2">
                  <div className="flex flex-wrap items-center gap-2 text-[11px]">
                    <span
                      className={`rounded px-2 py-0.5 font-semibold ${
                        msg.meta.confidence === "High"
                          ? "bg-signal-moss/15 text-signal-moss"
                          : msg.meta.confidence === "Medium"
                            ? "bg-ember-500/15 text-ember-600"
                            : "bg-steel-200 text-steel-600"
                      }`}
                    >
                      Confidence {msg.meta.confidence} ({Math.round(msg.meta.confidence_score * 100)}%)
                    </span>
                    <span className="font-mono text-steel-500">{msg.meta.model}</span>
                  </div>

                  {!!msg.meta.matched_work_orders?.length && (
                    <div>
                      <div className="mb-1 flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wide text-steel-500">
                        <ClipboardList className="h-3 w-3" /> Matched work orders
                      </div>
                      <ul className="space-y-1">
                        {msg.meta.matched_work_orders.slice(0, 5).map((wo) => (
                          <li key={wo.WorkOrder_ID} className="rounded-md border border-steel-200 bg-white px-2 py-1.5 font-mono text-[11px] text-steel-700">
                            {wo.WorkOrder_ID} · {wo.Equipment_Tag} · {wo.Date} · {wo.Failure_Mode} · {wo.Operator_Name} · {wo.Downtime_Hours}h
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {msg.meta.entity_links?.length > 0 && (
                    <div>
                      <div className="mb-1 flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wide text-steel-500">
                        <Link2 className="h-3 w-3" /> Entity links
                      </div>
                      <ul className="space-y-1">
                        {msg.meta.entity_links.slice(0, 6).map((l, idx) => (
                          <li key={idx} className="font-mono text-[11px] text-steel-700">
                            {l.from}{" "}
                            <span className="text-signal-cyan">{`-[${l.relation}]->`}</span>{" "}
                            {l.to}
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {msg.meta.sources?.length > 0 && (
                    <div>
                      <div className="mb-1 flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wide text-steel-500">
                        <FileText className="h-3 w-3" /> Sources
                      </div>
                      <div className="space-y-1.5">
                        {msg.meta.sources.map((s, idx) => (
                          <div key={idx} className="rounded-md bg-white px-2.5 py-2 text-[11px] border border-steel-200">
                            <div className="font-semibold text-steel-800">
                              {s.file}
                              {s.line_hint != null && (
                                <span className="ml-2 font-mono font-normal text-steel-500">chunk {s.line_hint}</span>
                              )}
                              <span className="ml-2 text-signal-cyan">score {s.score}</span>
                            </div>
                            <p className="mt-1 line-clamp-3 text-steel-600">{s.excerpt}</p>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {!!msg.meta.rca_steps?.length && (
                    <div>
                      <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-steel-500">
                        Recommended RCA steps
                      </div>
                      <ol className="list-decimal space-y-1 pl-4 text-[12px] text-steel-700">
                        {msg.meta.rca_steps.map((step, idx) => (
                          <li key={idx}>{step}</li>
                        ))}
                      </ol>
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        ))}
        {loading && (
          <div className="flex items-center gap-2 text-sm text-steel-500">
            <Loader2 className="h-4 w-4 animate-spin text-signal-cyan" />
            Grounding answer on your question via live records…
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      <div className="border-t border-steel-200 px-3 pb-2 pt-2">
        <div className="mb-2 flex gap-2 overflow-x-auto pb-1">
          {SUGGESTIONS.map((s) => (
            <button
              key={s}
              type="button"
              onClick={() => void send(s)}
              className="shrink-0 rounded-full border border-steel-200 bg-steel-50 px-3 py-1 text-[11px] text-steel-700 hover:border-signal-cyan hover:text-signal-cyan transition-colors"
            >
              {s.slice(0, 56)}…
            </button>
          ))}
        </div>
        <form onSubmit={onSubmit} className="flex gap-2">
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask anything — e.g. downtime for VALVE-V203, seal steps for PUMP-101A…"
            className="flex-1 rounded-lg border border-steel-300 bg-white px-3 py-2.5 text-sm outline-none ring-signal-cyan/30 focus:ring-2"
            disabled={loading}
          />
          <button
            type="submit"
            disabled={loading || !input.trim()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-steel-900 px-3.5 py-2.5 text-sm font-semibold text-white hover:bg-steel-800 disabled:opacity-50"
          >
            <Send className="h-4 w-4" />
            Send
          </button>
        </form>
      </div>
    </div>
  );
}
