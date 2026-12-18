from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

type JobStatus = Literal["PENDING", "RUNNING", "WAITING_APPROVAL", "DONE", "FAILED", "REJECTED"]
type Operation = Literal["analyze", "publish_report"]


class TaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=5, max_length=3500)
    operation: Operation = "analyze"
    batch_id: str = Field(default="manual", min_length=1, max_length=80, pattern=r"^[\w-]+$")


class ApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approved: bool
    approver: str = Field(min_length=1, max_length=80)


class Job(BaseModel):
    job_id: UUID
    question: str
    operation: Operation
    batch_id: str
    status: JobStatus = "PENDING"
    created_at: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())
    started_at: str | None = None
    finished_at: str | None = None
    attempts: int = 0
    answer: str | None = None
    error: str | None = None
    interrupt: dict | None = None
    approval: dict | None = None
    trace_id: str | None = None
    report_path: str | None = None
    token_usage: dict | None = None
