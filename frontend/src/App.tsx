import { useCallback, useEffect, useState } from "react";
import {
  exportUrl,
  getAuthStatus,
  getExtraction,
  listExtractions,
  patchExtraction,
  postSync,
  runPending,
  type ExtractionDetail,
  type ExtractionListItem,
} from "./api";
import "./App.css";

const STATUS_OPTIONS = [
  { value: "", label: "All statuses" },
  { value: "pending_review", label: "Pending review" },
  { value: "needs_followup", label: "Needs follow-up" },
  { value: "approved", label: "Approved" },
  { value: "rejected", label: "Rejected" },
];

export default function App() {
  const [connected, setConnected] = useState<boolean | null>(null);
  const [items, setItems] = useState<ExtractionListItem[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detail, setDetail] = useState<ExtractionDetail | null>(null);
  const [jsonDraft, setJsonDraft] = useState("");
  const [notesDraft, setNotesDraft] = useState("");

  const refresh = useCallback(async () => {
    setError(null);
    const s = await getAuthStatus();
    setConnected(s.connected);
    const list = await listExtractions(statusFilter || undefined);
    setItems(list);
  }, [statusFilter]);

  useEffect(() => {
    refresh().catch((e) => setError(String(e)));
  }, [refresh]);

  useEffect(() => {
    if (!selectedId) {
      setDetail(null);
      return;
    }
    getExtraction(selectedId)
      .then((d) => {
        setDetail(d);
        setJsonDraft(JSON.stringify(d.parsed_json ?? {}, null, 2));
        setNotesDraft(d.reviewer_notes ?? "");
      })
      .catch((e) => setError(String(e)));
  }, [selectedId]);

  async function onSync() {
    setBusy(true);
    setError(null);
    try {
      await postSync(40);
      await refresh();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }

  async function onRunPending() {
    setBusy(true);
    setError(null);
    try {
      await runPending(30);
      await refresh();
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }

  async function saveDraft() {
    if (!selectedId) return;
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(jsonDraft) as Record<string, unknown>;
    } catch {
      setError("Invalid JSON in extraction editor");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await patchExtraction(selectedId, {
        parsed_json: parsed,
        reviewer_notes: notesDraft,
      });
      await refresh();
      const d = await getExtraction(selectedId);
      setDetail(d);
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }

  async function setStatus(status: string) {
    if (!selectedId) return;
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(jsonDraft) as Record<string, unknown>;
    } catch {
      setError("Invalid JSON — fix before changing status");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await patchExtraction(selectedId, {
        status,
        reviewer_notes: notesDraft,
        parsed_json: parsed,
      });
      await refresh();
      if (detail) setDetail({ ...detail, status, parsed_json: parsed });
    } catch (e) {
      setError(String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="layout">
      <header className="header">
        <div>
          <h1>Data center alert review</h1>
          <p className="sub">
            Gmail Google Alerts → CBORG extraction → human validation
          </p>
        </div>
        <div className="toolbar">
          {connected === false && (
            <a className="btn primary" href="/auth/login">
              Connect Gmail
            </a>
          )}
          {connected && (
            <>
              <span className="pill ok">Gmail connected</span>
              <button
                type="button"
                className="btn"
                disabled={busy}
                onClick={() => onSync()}
              >
                Sync alerts
              </button>
              <button
                type="button"
                className="btn"
                disabled={busy}
                onClick={() => onRunPending()}
              >
                Run CBORG on new messages
              </button>
            </>
          )}
          <span className="export-group">
            Export approved:
            <a href={exportUrl("csv")} className="link-btn">
              CSV
            </a>
            <a href={exportUrl("jsonl")} className="link-btn">
              JSONL
            </a>
            <a href={exportUrl("parquet")} className="link-btn">
              Parquet
            </a>
          </span>
        </div>
      </header>

      {error && (
        <div className="banner error" role="alert">
          {error}
        </div>
      )}

      <div className="main">
        <aside className="sidebar">
          <label className="field">
            <span>Status</span>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              {STATUS_OPTIONS.map((o) => (
                <option key={o.value || "all"} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            className="btn ghost"
            onClick={() => refresh().catch((e) => setError(String(e)))}
          >
            Refresh list
          </button>
          <ul className="list">
            {items.map((row) => (
              <li key={row.id}>
                <button
                  type="button"
                  className={
                    row.id === selectedId ? "row active" : "row"
                  }
                  onClick={() => setSelectedId(row.id)}
                >
                  <span className="row-title">{row.subject || "(no subject)"}</span>
                  <span className={`badge status-${row.status}`}>{row.status}</span>
                  {row.validation_error && (
                    <span className="badge warn">schema</span>
                  )}
                </button>
              </li>
            ))}
          </ul>
        </aside>

        <section className="detail">
          {!selectedId && (
            <p className="empty">Select an extraction to review.</p>
          )}
          {detail && (
            <>
              <div className="detail-head">
                <h2>{detail.subject}</h2>
                <a
                  href={detail.gmail_url}
                  target="_blank"
                  rel="noreferrer"
                  className="btn small"
                >
                  Open in Gmail
                </a>
              </div>
              <div className="grid-two">
                <div className="panel">
                  <h3>Email body</h3>
                  <pre className="body-preview">{detail.body_text}</pre>
                  <h4>Links</h4>
                  <ul>
                    {detail.source_urls.map((u) => (
                      <li key={u}>
                        <a href={u} target="_blank" rel="noreferrer">
                          {u}
                        </a>
                      </li>
                    ))}
                  </ul>
                </div>
                <div className="panel">
                  <h3>Extracted JSON</h3>
                  {detail.validation_error && (
                    <p className="warn-text">
                      Validation: {detail.validation_error}
                    </p>
                  )}
                  <textarea
                    className="mono json-edit"
                    value={jsonDraft}
                    onChange={(e) => setJsonDraft(e.target.value)}
                    spellCheck={false}
                  />
                  <label className="field">
                    <span>Reviewer notes</span>
                    <textarea
                      value={notesDraft}
                      onChange={(e) => setNotesDraft(e.target.value)}
                      rows={3}
                    />
                  </label>
                  <div className="actions">
                    <button
                      type="button"
                      className="btn"
                      disabled={busy}
                      onClick={() => saveDraft()}
                    >
                      Save draft
                    </button>
                    <button
                      type="button"
                      className="btn ok"
                      disabled={busy}
                      onClick={() => setStatus("approved")}
                    >
                      Approve
                    </button>
                    <button
                      type="button"
                      className="btn danger"
                      disabled={busy}
                      onClick={() => setStatus("rejected")}
                    >
                      Reject
                    </button>
                    <button
                      type="button"
                      className="btn"
                      disabled={busy}
                      onClick={() => setStatus("needs_followup")}
                    >
                      Mark needs follow-up
                    </button>
                  </div>
                  <details>
                    <summary>Raw model output</summary>
                    <pre className="raw-out">{detail.raw_model_output}</pre>
                  </details>
                </div>
              </div>
            </>
          )}
        </section>
      </div>
    </div>
  );
}
