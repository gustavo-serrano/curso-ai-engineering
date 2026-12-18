from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool

type JobStatus = Literal["PENDING", "RUNNING", "WAITING_APPROVAL", "DONE", "FAILED", "REJECTED"]
type Operation = Literal["analyze", "publish_report"]


class TaskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=5, max_length=3500)
    operation: Operation = "analyze"
    batch_id: str = Field(default="manual", min_length=1, max_length=80, pattern=r"^[\w-]+$")
    conversation_id: UUID | None = None


class ApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approved: StrictBool
    approver: str = Field(min_length=1, max_length=80)


class TokenUsage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)


class HumanInterrupt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["publish_report"]
    critical: Literal[True]
    reason: str
    job_id: UUID
    preview: str = Field(max_length=500)


class Job(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: UUID
    conversation_id: UUID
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
    interrupt: HumanInterrupt | None = None
    approval: ApprovalRequest | None = None
    trace_id: str | None = None
    report_path: str | None = None
    token_usage: TokenUsage | None = None


class HealthResponse(BaseModel):
    status: Literal["ok"]
    redis: Literal["ok"]


class ConversationResponse(BaseModel):
    conversation_id: UUID
    jobs: list[Job]
