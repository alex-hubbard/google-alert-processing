from datetime import datetime
from enum import Enum
from typing import Any, Optional

from sqlalchemy import Column, JSON
from sqlmodel import Field, SQLModel


class ExtractionStatus(str, Enum):
    pending_review = "pending_review"
    approved = "approved"
    rejected = "rejected"
    needs_followup = "needs_followup"


class AlertMessage(SQLModel, table=True):
    __tablename__ = "alert_message"

    id: str = Field(primary_key=True, description="Gmail message id")
    thread_id: str = Field(index=True)
    received_at: Optional[datetime] = Field(default=None, index=True)
    subject: str = ""
    snippet: str = ""
    body_text: str = ""
    source_urls_json: str = "[]"  # JSON array of strings
    labels_json: str = "[]"
    sync_run_id: Optional[str] = Field(default=None, index=True)
    created_at: datetime = Field(default_factory=datetime.utcnow)


class Extraction(SQLModel, table=True):
    __tablename__ = "extraction"

    id: Optional[int] = Field(default=None, primary_key=True)
    alert_message_id: str = Field(foreign_key="alert_message.id", index=True)
    model: str = ""
    prompt_version: str = "v1"
    raw_model_output: str = ""
    parsed_json: Optional[dict[str, Any]] = Field(
        default=None,
        sa_column=Column(JSON),
    )
    status: ExtractionStatus = Field(default=ExtractionStatus.pending_review, index=True)
    reviewer_notes: str = ""
    validation_error: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)
