"""Estado compartido con autoría, revisiones y dependencia entre aportes."""

from __future__ import annotations

import operator
from typing import Annotated, Literal

from langgraph.graph import MessagesState
from pydantic import BaseModel, ConfigDict, Field

type AgentName = Literal["researcher", "analyst"]
type NextAgent = Literal["researcher", "analyst", "synthesize", "stop"]
type SearchMethod = Literal["semantic", "bm25", "hybrid"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Source(Contract):
    source_id: str
    title: str
    text: str
    reference: str
    dataset_id: str | None = None


class MethodMetrics(Contract):
    method: SearchMethod
    precision_at_5: float = Field(ge=0, le=1, allow_inf_nan=False)
    recall_at_5: float = Field(ge=0, le=1, allow_inf_nan=False)
    latency_ms: float = Field(ge=0, allow_inf_nan=False)


class AnalysisReport(Contract):
    dataset_id: str
    dataset_sha256: str
    source_id: str
    questions: int = Field(gt=0)
    methods: list[MethodMetrics]
    candidate: SearchMethod
    baseline: SearchMethod
    precision_delta: float
    recall_delta: float
    latency_delta_ms: float
    quality_equal: bool
    limitations: list[str]


class Contribution(Contract):
    agent: AgentName
    revision: int = Field(ge=1)
    based_on_revision: int | None = None
    instruction: str
    sources: list[Source] = Field(default_factory=list)
    analysis: AnalysisReport | None = None
    tool_name: str
    tool_args: dict[str, str]
    error: str | None = None


class Decision(Contract):
    next_agent: NextAgent
    instruction: str = Field(min_length=1, max_length=240)
    reason: str = Field(
        min_length=1, max_length=180, description="Motivo breve y público de delegación."
    )


class ResearchPlan(Contract):
    query: str = Field(min_length=1, max_length=180)


class AnalysisPlan(Contract):
    dataset_id: str = Field(min_length=1, max_length=80)
    candidate: SearchMethod
    baseline: SearchMethod


class Synthesis(Contract):
    explanation: str = Field(min_length=20, max_length=1600)
    recommendation: str = Field(min_length=20, max_length=1000)
    citations: list[str] = Field(min_length=2, max_length=4)


class OrchestratorState(MessagesState):
    objective: str
    previous_context: str
    next_agent: NextAgent
    instruction: str
    decisions: Annotated[list[Decision], operator.add]
    contributions: Annotated[list[Contribution], operator.add]
    delegations: int
    validation_feedback: list[str]
    approved: bool
    status: Literal["running", "complete", "incomplete"]
    final_answer: str


def latest(state: OrchestratorState, agent: AgentName) -> Contribution | None:
    return next((c for c in reversed(state["contributions"]) if c.agent == agent), None)
