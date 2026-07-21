const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...init?.headers,
    },
    cache: "no-store",
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || `Request failed: ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export type Insights = {
  equipment_entities: number;
  work_orders: number;
  failure_patterns: number;
  standards: number;
  total_nodes: number;
  total_edges: number;
  failure_modes: string[];
  by_type: Record<string, number>;
  top_failure_patterns: [string, number][];
  high_risk_assets: Array<{
    equipment_tag: string;
    risk_level: string;
    event_count: number;
    top_failure?: string;
    warnings?: Array<{ severity: string; message: string }>;
  }>;
  compliance_flags: number;
  compliance_by_severity: Record<string, number>;
  compliance_cards: Array<{ title: string; value: number; detail: string }>;
  documents_indexed: string[];
  rag: { chunk_count: number; backend: string; sources: Record<string, number> };
};

export type GraphPayload = {
  nodes: Array<{
    id: string;
    data: Record<string, unknown>;
    position: { x: number; y: number };
    type?: string;
    style?: Record<string, string | number>;
  }>;
  edges: Array<{
    id: string;
    source: string;
    target: string;
    label?: string;
    data?: Record<string, unknown>;
    animated?: boolean;
    style?: Record<string, string | number>;
  }>;
  stats: Record<string, unknown>;
  focus?: string | null;
  view?: {
    mode?: string;
    focus?: string | null;
    visible_nodes?: number;
    visible_edges?: number;
  };
};

export type ChatResponse = {
  answer: string;
  confidence: string;
  confidence_score: number;
  sources: Array<{
    file: string;
    excerpt: string;
    score: number;
    line_hint?: number;
  }>;
  entity_links: Array<{ from: string; relation: string; to: string }>;
  matched_work_orders?: Array<Record<string, string>>;
  rca_steps: string[];
  model: string;
  question?: string;
};

export type ComplianceAudit = {
  audit_timestamp: string;
  flag_count: number;
  by_severity: Record<string, number>;
  flags: Array<{
    rule_id: string;
    severity: string;
    equipment_tag?: string;
    work_order?: string;
    message: string;
    standard: string;
    section?: string;
    source_document?: string;
  }>;
  summary_cards: Array<{ title: string; value: number; detail: string }>;
  standards_in_scope: string[];
  compliant: boolean;
};

export type DocumentInfo = {
  name: string;
  path: string;
  size: number;
  origin: string;
  modified: number;
};

export const api = {
  health: () => request<{ status: string; ready: boolean; groq_configured: boolean; gemini_configured: boolean }>("/api/v1/health"),
  insights: () => request<Insights>("/api/v1/insights"),
  graph: (focus?: string | null, mode: "auto" | "overview" | "focus" = "auto") =>
    request<GraphPayload>(
      `/api/v1/graph?mode=${mode}${focus ? `&focus=${encodeURIComponent(focus)}` : ""}`
    ),
  graphEquipment: () =>
    request<{ equipment: Array<{ id: string; label: string; connections: number }> }>("/api/v1/graph/equipment"),
  node: (id: string) => request<{ node: Record<string, unknown>; neighborhood: GraphPayload }>(`/api/v1/graph/node/${encodeURIComponent(id)}`),
  documents: () => request<{ documents: DocumentInfo[]; rag: Insights["rag"] }>("/api/v1/documents"),
  documentContent: (name: string) => request<{ name: string; type: string; content?: string; preview?: unknown[] }>(`/api/v1/documents/${encodeURIComponent(name)}/content`),
  ingest: async (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<{
      status: string;
      filename: string;
      chunks_indexed: number;
      entities: Record<string, unknown>;
      graph: { nodes: number; edges: number };
    }>("/api/v1/ingest", { method: "POST", body: form, headers: {} });
  },
  chat: (message: string) =>
    request<ChatResponse>("/api/v1/copilot/chat", {
      method: "POST",
      body: JSON.stringify({ message }),
    }),
  complianceAudit: () => request<ComplianceAudit>("/api/v1/compliance/audit"),
  rca: (tag: string) => request<Record<string, unknown>>(`/api/v1/rca/${encodeURIComponent(tag)}`),
  workOrders: (tag?: string) =>
    request<{ count: number; work_orders: Array<Record<string, string>> }>(
      `/api/v1/work-orders${tag ? `?equipment_tag=${encodeURIComponent(tag)}` : ""}`
    ),
};

export { API_BASE };
