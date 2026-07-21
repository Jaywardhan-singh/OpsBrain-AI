"use client";

import { useCallback, useEffect, useState } from "react";
import { api, type DocumentInfo } from "@/lib/api";
import { FileUp, Loader2, CheckCircle2, FileText, Upload } from "lucide-react";

type Props = {
  onIngested: () => void;
};

export default function DocumentUploader({ onIngested }: Props) {
  const [docs, setDocs] = useState<DocumentInfo[]>([]);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState<{ name: string; content: string } | null>(null);

  const refresh = useCallback(async () => {
    try {
      const res = await api.documents();
      setDocs(res.documents);
    } catch {
      /* backend may still be starting */
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function uploadFiles(files: FileList | File[]) {
    const list = Array.from(files);
    if (!list.length) return;
    setUploading(true);
    setError(null);
    setStatus(null);
    try {
      for (const file of list) {
        const res = await api.ingest(file);
        setStatus(
          `Ingested ${res.filename} · ${res.chunks_indexed} chunks · graph ${res.graph.nodes} nodes / ${res.graph.edges} edges`
        );
      }
      await refresh();
      onIngested();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  }

  async function openDoc(name: string) {
    try {
      const res = await api.documentContent(name);
      if (res.type === "csv") {
        setPreview({
          name,
          content: JSON.stringify(res.preview ?? [], null, 2),
        });
      } else {
        setPreview({ name, content: res.content || "" });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not open document");
    }
  }

  return (
    <div className="space-y-3">
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          if (e.dataTransfer.files?.length) void uploadFiles(e.dataTransfer.files);
        }}
        className={`relative overflow-hidden rounded-xl border-2 border-dashed px-4 py-5 transition-colors ${
          dragging
            ? "border-signal-cyan bg-signal-cyan/10"
            : "border-steel-300/80 bg-white/70 hover:border-steel-400"
        }`}
      >
        <div className="flex items-start gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-ember-500/15 text-ember-600">
            <FileUp className="h-5 w-5" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="font-display text-sm font-semibold text-steel-900">Document intake</div>
            <p className="mt-0.5 text-xs text-steel-600">
              Drop P&amp;ID extracts, OEM manuals, work-order CSVs, or inspection reports (.txt .csv .pdf .md)
            </p>
            <label className="mt-3 inline-flex cursor-pointer items-center gap-2 rounded-md bg-steel-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-steel-800">
              <Upload className="h-3.5 w-3.5" />
              Choose files
              <input
                type="file"
                className="hidden"
                multiple
                accept=".txt,.md,.csv,.pdf"
                onChange={(e) => e.target.files && void uploadFiles(e.target.files)}
              />
            </label>
          </div>
          {uploading && <Loader2 className="h-5 w-5 animate-spin text-signal-cyan" />}
        </div>
      </div>

      {status && (
        <div className="flex items-start gap-2 rounded-lg border border-signal-moss/30 bg-signal-moss/10 px-3 py-2 text-xs text-signal-moss">
          <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          {status}
        </div>
      )}
      {error && (
        <div className="rounded-lg border border-signal-crimson/30 bg-signal-crimson/10 px-3 py-2 text-xs text-signal-crimson">
          {error}
        </div>
      )}

      <div className="rounded-xl border border-steel-300/60 bg-white/80 p-3">
        <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-steel-500">
          Indexed corpus ({docs.length})
        </div>
        <ul className="max-h-40 space-y-1 overflow-y-auto">
          {docs.map((d) => (
            <li key={`${d.origin}-${d.name}`}>
              <button
                type="button"
                onClick={() => void openDoc(d.name)}
                className="flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-xs hover:bg-steel-100"
              >
                <FileText className="h-3.5 w-3.5 text-signal-cyan" />
                <span className="flex-1 truncate font-medium text-steel-800">{d.name}</span>
                <span className="font-mono text-[10px] text-steel-500">{d.origin}</span>
              </button>
            </li>
          ))}
          {!docs.length && <li className="px-2 py-2 text-xs text-steel-500">No documents yet — waiting for backend seed data.</li>}
        </ul>
      </div>

      {preview && (
        <div className="rounded-xl border border-steel-300/60 bg-steel-950 p-3 text-steel-100">
          <div className="mb-2 flex items-center justify-between">
            <span className="font-mono text-xs text-signal-cyan">{preview.name}</span>
            <button type="button" className="text-[11px] text-steel-400 hover:text-white" onClick={() => setPreview(null)}>
              Close
            </button>
          </div>
          <pre className="max-h-48 overflow-auto whitespace-pre-wrap font-mono text-[11px] leading-relaxed text-steel-200">
            {preview.content.slice(0, 4000)}
            {preview.content.length > 4000 ? "\n…" : ""}
          </pre>
        </div>
      )}
    </div>
  );
}
