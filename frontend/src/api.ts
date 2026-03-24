const base = import.meta.env.VITE_API_BASE || "";

async function parseError(res: Response): Promise<string> {
  try {
    const j = await res.json();
    return (j as { detail?: string }).detail || res.statusText;
  } catch {
    return res.statusText;
  }
}

export async function getAuthStatus(): Promise<{ connected: boolean }> {
  const res = await fetch(`${base}/api/auth/status`);
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export type ExtractionListItem = {
  id: number;
  alert_message_id: string;
  status: string;
  model: string;
  prompt_version: string;
  parsed_json: Record<string, unknown> | null;
  validation_error: string | null;
  reviewer_notes: string;
  subject: string;
  snippet: string;
  received_at: string | null;
};

export async function listExtractions(
  status?: string
): Promise<ExtractionListItem[]> {
  const q = status ? `?status_filter=${encodeURIComponent(status)}` : "";
  const res = await fetch(`${base}/api/extractions${q}`);
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export type ExtractionDetail = {
  id: number;
  alert_message_id: string;
  status: string;
  model: string;
  prompt_version: string;
  parsed_json: Record<string, unknown> | null;
  raw_model_output: string;
  validation_error: string | null;
  reviewer_notes: string;
  subject: string;
  body_text: string;
  source_urls: string[];
  gmail_url: string;
};

export async function getExtraction(id: number): Promise<ExtractionDetail> {
  const res = await fetch(`${base}/api/extractions/${id}`);
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function patchExtraction(
  id: number,
  body: {
    parsed_json?: Record<string, unknown>;
    status?: string;
    reviewer_notes?: string;
  }
): Promise<void> {
  const res = await fetch(`${base}/api/extractions/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(await parseError(res));
}

export async function postSync(maxMessages: number): Promise<unknown> {
  const res = await fetch(`${base}/api/sync`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      max_messages: maxMessages,
      query: "from:googlealerts-noreply@google.com",
    }),
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function runExtraction(messageId: string): Promise<unknown> {
  const res = await fetch(`${base}/api/extractions/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message_id: messageId }),
  });
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export async function runPending(limit: number): Promise<unknown> {
  const res = await fetch(
    `${base}/api/extractions/run-pending?limit=${limit}`,
    { method: "POST" }
  );
  if (!res.ok) throw new Error(await parseError(res));
  return res.json();
}

export function exportUrl(format: "csv" | "jsonl" | "parquet"): string {
  return `${base}/api/exports/approved?format=${format}`;
}
