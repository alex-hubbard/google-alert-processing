import csv
import io
import json
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
from sqlmodel import Session, select

from app.models import AlertMessage, Extraction, ExtractionStatus


def _flatten(obj: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in obj.items():
        key = f"{prefix}{k}" if not prefix else f"{prefix}.{k}"
        if isinstance(v, dict):
            out.update(_flatten(v, key + "."))
        elif isinstance(v, list):
            out[key] = json.dumps(v)
        else:
            out[key] = v
    return out


def approved_rows(session: Session) -> list[dict[str, Any]]:
    stmt = (
        select(Extraction, AlertMessage)
        .join(AlertMessage, Extraction.alert_message_id == AlertMessage.id)
        .where(Extraction.status == ExtractionStatus.approved)
    )
    rows: list[dict[str, Any]] = []
    for ext, msg in session.exec(stmt).all():
        base = {
            "gmail_message_id": msg.id,
            "gmail_thread_id": msg.thread_id,
            "subject": msg.subject,
            "received_at": msg.received_at.isoformat() if msg.received_at else "",
            "extraction_id": ext.id,
            "model": ext.model,
            "prompt_version": ext.prompt_version,
            "reviewer_notes": ext.reviewer_notes,
        }
        if ext.parsed_json:
            flat = _flatten(ext.parsed_json)
            base.update(flat)
        rows.append(base)
    return rows


def to_csv(rows: list[dict[str, Any]]) -> bytes:
    if not rows:
        return b""
    fieldnames: set[str] = set()
    for r in rows:
        fieldnames.update(r.keys())
    cols = sorted(fieldnames)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in cols})
    return buf.getvalue().encode("utf-8")


def to_jsonl(rows: list[dict[str, Any]]) -> bytes:
    lines = [json.dumps(r, ensure_ascii=False) for r in rows]
    return ("\n".join(lines) + ("\n" if lines else "")).encode("utf-8")


def to_parquet(rows: list[dict[str, Any]]) -> bytes:
    if not rows:
        return b""
    cols: set[str] = set()
    for r in rows:
        cols.update(r.keys())
    names = sorted(cols)
    arrays = []
    for name in names:
        col_data = []
        for r in rows:
            v = r.get(name, "")
            if v is None:
                col_data.append("")
            elif isinstance(v, (dict, list)):
                col_data.append(json.dumps(v))
            else:
                col_data.append(v)
        arrays.append(pa.array(col_data, type=pa.string()))
    table = pa.table({n: a for n, a in zip(names, arrays, strict=True)})
    sink = io.BytesIO()
    pq.write_table(table, sink)
    return sink.getvalue()
