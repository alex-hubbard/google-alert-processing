import json
import re
from base64 import urlsafe_b64decode
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import Any
from uuid import uuid4

import html2text
from bs4 import BeautifulSoup
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from sqlmodel import Session

from app.models import AlertMessage

GOOGLE_ALERTS_QUERY = "from:googlealerts-noreply@google.com"


def _decode_body(data: dict[str, Any] | None) -> bytes:
    if not data:
        return b""
    raw = data.get("data", "")
    padded = raw + "=" * (-len(raw) % 4)
    return urlsafe_b64decode(padded.encode("utf-8"))


def _walk_parts(
    payload: dict[str, Any],
) -> tuple[str, str]:
    """Return (html_accumulated, plain_accumulated)."""
    html_chunks: list[str] = []
    plain_chunks: list[str] = []
    mime = payload.get("mimeType", "")

    if mime == "multipart/alternative" or mime == "multipart/mixed":
        for part in payload.get("parts") or []:
            h, p = _walk_parts(part)
            html_chunks.append(h)
            plain_chunks.append(p)
    elif mime == "text/html":
        raw = _decode_body(payload.get("body"))
        html_chunks.append(raw.decode("utf-8", errors="replace"))
    elif mime == "text/plain":
        raw = _decode_body(payload.get("body"))
        plain_chunks.append(raw.decode("utf-8", errors="replace"))

    return ("".join(html_chunks), "\n".join(plain_chunks))


def html_to_text(html: str) -> str:
    if not html.strip():
        return ""
    h = html2text.HTML2Text()
    h.ignore_links = False
    h.body_width = 0
    return h.handle(html).strip()


def extract_urls(html: str, plain: str) -> list[str]:
    urls: set[str] = set()
    for m in re.finditer(r"https?://[^\s\"'<>)\]]+", html or ""):
        urls.add(m.group(0).rstrip(").,;"))
    for m in re.finditer(r"https?://[^\s]+", plain or ""):
        urls.add(m.group(0).rstrip(").,;"))
    soup = BeautifulSoup(html or "", "html.parser")
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith("http"):
            urls.add(href.split("&")[0])
    return sorted(urls)


def parse_internal_date_ms(msg: dict[str, Any]) -> datetime | None:
    internal = msg.get("internalDate")
    if not internal:
        return None
    try:
        ms = int(internal)
        return datetime.utcfromtimestamp(ms / 1000.0)
    except (TypeError, ValueError):
        return None


class GmailSyncService:
    def __init__(self, creds: Credentials):
        self._service = build("gmail", "v1", credentials=creds, cache_discovery=False)

    def list_message_ids(
        self,
        query: str = GOOGLE_ALERTS_QUERY,
        max_results: int = 50,
        page_token: str | None = None,
    ) -> tuple[list[str], str | None]:
        resp = (
            self._service.users()
            .messages()
            .list(
                userId="me",
                q=query,
                maxResults=max_results,
                pageToken=page_token,
            )
            .execute()
        )
        ids = [m["id"] for m in resp.get("messages") or []]
        return ids, resp.get("nextPageToken")

    def get_message_full(self, message_id: str) -> dict[str, Any]:
        return (
            self._service.users()
            .messages()
            .get(userId="me", id=message_id, format="full")
            .execute()
        )

    def fetch_and_upsert(
        self,
        session: Session,
        message_id: str,
        sync_run_id: str | None = None,
    ) -> AlertMessage:
        raw = self.get_message_full(message_id)
        payload = raw.get("payload") or {}
        headers = {h["name"].lower(): h["value"] for h in payload.get("headers", [])}
        subject = headers.get("subject", "")
        html, plain = _walk_parts(payload)
        if html and not plain:
            body_text = html_to_text(html)
        elif plain:
            body_text = plain.strip()
        elif html:
            body_text = html_to_text(html)
        else:
            body_text = ""

        urls = extract_urls(html, plain or body_text)
        labels = raw.get("labelIds") or []
        received = parse_internal_date_ms(raw)

        existing = session.get(AlertMessage, message_id)
        urls_json = json.dumps(urls)
        labels_json = json.dumps(labels)

        if existing:
            existing.thread_id = raw.get("threadId", existing.thread_id)
            existing.received_at = received or existing.received_at
            existing.subject = subject
            existing.snippet = raw.get("snippet", "") or ""
            existing.body_text = body_text
            existing.source_urls_json = urls_json
            existing.labels_json = labels_json
            if sync_run_id:
                existing.sync_run_id = sync_run_id
            session.add(existing)
            session.commit()
            session.refresh(existing)
            return existing

        am = AlertMessage(
            id=message_id,
            thread_id=raw.get("threadId", ""),
            received_at=received,
            subject=subject,
            snippet=raw.get("snippet", "") or "",
            body_text=body_text,
            source_urls_json=urls_json,
            labels_json=labels_json,
            sync_run_id=sync_run_id,
        )
        session.add(am)
        session.commit()
        session.refresh(am)
        return am


def sync_google_alerts(
    session: Session,
    creds: Credentials,
    max_messages: int = 25,
    query: str = GOOGLE_ALERTS_QUERY,
) -> tuple[str, int]:
    """Returns (sync_run_id, number of messages upserted)."""
    run_id = str(uuid4())
    svc = GmailSyncService(creds)
    collected: list[str] = []
    page_token = None
    while len(collected) < max_messages:
        batch_size = min(50, max_messages - len(collected))
        ids, next_tok = svc.list_message_ids(
            query=query,
            max_results=batch_size,
            page_token=page_token,
        )
        collected.extend(ids)
        if not next_tok or not ids:
            break
        page_token = next_tok

    collected = collected[:max_messages]
    count = 0
    for mid in collected:
        svc.fetch_and_upsert(session, mid, sync_run_id=run_id)
        count += 1
    return run_id, count
