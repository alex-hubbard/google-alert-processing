import json
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from app.config import settings
from app.database import get_session, init_db
from app.extraction.cborg import CborgExtractor
from app.export_util import approved_rows, to_csv, to_jsonl, to_parquet
from app.gmail.oauth import build_credentials_from_token_file, get_oauth_flow, save_credentials
from app.gmail.sync import sync_google_alerts
from app.models import AlertMessage, Extraction, ExtractionStatus

app = FastAPI(title="Google Alert DC Processing", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        settings.frontend_origin,
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _startup() -> None:
    init_db()


def get_creds():
    creds = build_credentials_from_token_file()
    if not creds:
        raise HTTPException(status_code=401, detail="Gmail not connected. Visit /auth/login")
    return creds


SessionDep = Annotated[Session, Depends(get_session)]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/auth/login")
def auth_login() -> RedirectResponse:
    flow = get_oauth_flow()
    authorization_url, _state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
    )
    return RedirectResponse(authorization_url)


@app.get("/auth/callback")
def auth_callback(request: Request) -> RedirectResponse:
    flow = get_oauth_flow()
    try:
        flow.fetch_token(authorization_response=str(request.url))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"OAuth failed: {e}") from e
    creds = flow.credentials
    save_credentials(creds)
    return RedirectResponse(f"{settings.frontend_origin}/?connected=1")


@app.get("/api/auth/status")
def auth_status() -> dict[str, bool]:
    return {"connected": build_credentials_from_token_file() is not None}


class SyncBody(BaseModel):
    max_messages: int = Field(default=25, ge=1, le=200)
    query: str = "from:googlealerts-noreply@google.com"


@app.post("/api/sync")
def api_sync(
    body: SyncBody,
    session: SessionDep,
    creds=Depends(get_creds),
) -> dict[str, Any]:
    run_id, count = sync_google_alerts(
        session,
        creds,
        max_messages=body.max_messages,
        query=body.query,
    )
    return {"sync_run_id": run_id, "messages_upserted": count}


@app.get("/api/messages")
def list_messages(
    session: SessionDep,
    q: str | None = None,
    limit: int = Query(default=100, le=500),
) -> list[dict[str, Any]]:
    stmt = (
        select(AlertMessage)
        .order_by(col(AlertMessage.received_at).desc())
        .limit(limit * 4 if q else limit)
    )
    rows = session.exec(stmt).all()
    out: list[dict[str, Any]] = []
    for m in rows:
        if q and q.lower() not in (m.subject + m.body_text).lower():
            continue
        if len(out) >= limit:
            break
        extr = session.exec(
            select(Extraction).where(Extraction.alert_message_id == m.id)
        ).first()
        out.append(
            {
                "id": m.id,
                "thread_id": m.thread_id,
                "received_at": m.received_at.isoformat() if m.received_at else None,
                "subject": m.subject,
                "snippet": m.snippet,
                "source_urls": json.loads(m.source_urls_json or "[]"),
                "extraction_id": extr.id if extr else None,
                "extraction_status": extr.status.value if extr else None,
            }
        )
    return out


class RunExtractionBody(BaseModel):
    message_id: str


@app.post("/api/extractions/run")
async def run_extraction(
    body: RunExtractionBody,
    session: SessionDep,
) -> dict[str, Any]:
    msg = session.get(AlertMessage, body.message_id)
    if not msg:
        raise HTTPException(status_code=404, detail="Message not found")
    ext = session.exec(
        select(Extraction).where(Extraction.alert_message_id == msg.id)
    ).first()
    extractor = CborgExtractor()
    urls = json.loads(msg.source_urls_json or "[]")
    parsed, raw, verr = await extractor.extract(msg.subject, msg.body_text, urls)
    now = datetime.utcnow()
    if ext:
        ext.model = settings.cborg_model
        ext.prompt_version = settings.extraction_prompt_version
        ext.raw_model_output = raw
        ext.parsed_json = parsed
        ext.validation_error = verr
        ext.status = (
            ExtractionStatus.pending_review if parsed else ExtractionStatus.needs_followup
        )
        ext.updated_at = now
        session.add(ext)
        session.commit()
        session.refresh(ext)
        return {
            "extraction_id": ext.id,
            "status": ext.status.value,
            "validation_error": verr,
        }
    new_ext = Extraction(
        alert_message_id=msg.id,
        model=settings.cborg_model,
        prompt_version=settings.extraction_prompt_version,
        raw_model_output=raw,
        parsed_json=parsed,
        status=(
            ExtractionStatus.pending_review if parsed else ExtractionStatus.needs_followup
        ),
        validation_error=verr,
        created_at=now,
        updated_at=now,
    )
    session.add(new_ext)
    session.commit()
    session.refresh(new_ext)
    return {
        "extraction_id": new_ext.id,
        "status": new_ext.status.value,
        "validation_error": verr,
    }


@app.post("/api/extractions/run-pending")
async def run_pending_extractions(
    session: SessionDep,
    limit: int = Query(default=20, le=100),
) -> dict[str, Any]:
    """Run CBORG on messages that have no extraction row yet."""
    msgs = session.exec(select(AlertMessage)).all()
    missing: list[AlertMessage] = []
    for m in msgs:
        ex = session.exec(
            select(Extraction).where(Extraction.alert_message_id == m.id)
        ).first()
        if not ex:
            missing.append(m)
        if len(missing) >= limit:
            break
    extractor = CborgExtractor()
    results: list[dict[str, Any]] = []
    for msg in missing:
        urls = json.loads(msg.source_urls_json or "[]")
        parsed, raw, verr = await extractor.extract(msg.subject, msg.body_text, urls)
        now = datetime.utcnow()
        new_ext = Extraction(
            alert_message_id=msg.id,
            model=settings.cborg_model,
            prompt_version=settings.extraction_prompt_version,
            raw_model_output=raw,
            parsed_json=parsed,
            status=(
                ExtractionStatus.pending_review
                if parsed
                else ExtractionStatus.needs_followup
            ),
            validation_error=verr,
            created_at=now,
            updated_at=now,
        )
        session.add(new_ext)
        session.commit()
        session.refresh(new_ext)
        results.append(
            {
                "message_id": msg.id,
                "extraction_id": new_ext.id,
                "status": new_ext.status.value,
                "validation_error": verr,
            }
        )
    return {"processed": len(results), "results": results}


class PatchExtractionBody(BaseModel):
    parsed_json: dict[str, Any] | None = None
    status: ExtractionStatus | None = None
    reviewer_notes: str | None = None


@app.patch("/api/extractions/{extraction_id}")
def patch_extraction(
    extraction_id: int,
    body: PatchExtractionBody,
    session: SessionDep,
) -> dict[str, Any]:
    ext = session.get(Extraction, extraction_id)
    if not ext:
        raise HTTPException(status_code=404, detail="Extraction not found")
    if body.parsed_json is not None:
        ext.parsed_json = body.parsed_json
    if body.status is not None:
        ext.status = body.status
    if body.reviewer_notes is not None:
        ext.reviewer_notes = body.reviewer_notes
    ext.updated_at = datetime.utcnow()
    session.add(ext)
    session.commit()
    session.refresh(ext)
    return {"id": ext.id, "status": ext.status.value}


@app.get("/api/extractions")
def list_extractions(
    session: SessionDep,
    status_filter: ExtractionStatus | None = Query(default=None),
) -> list[dict[str, Any]]:
    stmt = select(Extraction).order_by(col(Extraction.updated_at).desc())
    if status_filter is not None:
        stmt = stmt.where(Extraction.status == status_filter)
    rows = session.exec(stmt).all()
    out: list[dict[str, Any]] = []
    for e in rows:
        msg = session.get(AlertMessage, e.alert_message_id)
        out.append(
            {
                "id": e.id,
                "alert_message_id": e.alert_message_id,
                "status": e.status.value,
                "model": e.model,
                "prompt_version": e.prompt_version,
                "parsed_json": e.parsed_json,
                "validation_error": e.validation_error,
                "reviewer_notes": e.reviewer_notes,
                "subject": msg.subject if msg else "",
                "snippet": msg.snippet if msg else "",
                "received_at": msg.received_at.isoformat() if msg and msg.received_at else None,
            }
        )
    return out


@app.get("/api/extractions/{extraction_id}")
def get_extraction(extraction_id: int, session: SessionDep) -> dict[str, Any]:
    ext = session.get(Extraction, extraction_id)
    if not ext:
        raise HTTPException(status_code=404, detail="Not found")
    msg = session.get(AlertMessage, ext.alert_message_id)
    return {
        "id": ext.id,
        "alert_message_id": ext.alert_message_id,
        "status": ext.status.value,
        "model": ext.model,
        "prompt_version": ext.prompt_version,
        "parsed_json": ext.parsed_json,
        "raw_model_output": ext.raw_model_output,
        "validation_error": ext.validation_error,
        "reviewer_notes": ext.reviewer_notes,
        "subject": msg.subject if msg else "",
        "body_text": msg.body_text if msg else "",
        "source_urls": json.loads(msg.source_urls_json or "[]") if msg else [],
        "gmail_url": f"https://mail.google.com/mail/u/0/#inbox/{ext.alert_message_id}",
    }


Format = Literal["csv", "jsonl", "parquet"]


@app.get("/api/exports/approved")
def export_approved(
    session: SessionDep,
    format: Format = Query(default="jsonl"),
) -> Response:
    rows = approved_rows(session)
    if format == "csv":
        data = to_csv(rows)
        media = "text/csv"
        ext = "csv"
    elif format == "jsonl":
        data = to_jsonl(rows)
        media = "application/x-ndjson"
        ext = "jsonl"
    else:
        data = to_parquet(rows)
        media = "application/octet-stream"
        ext = "parquet"
    return Response(
        content=data,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="approved.{ext}"'},
    )
