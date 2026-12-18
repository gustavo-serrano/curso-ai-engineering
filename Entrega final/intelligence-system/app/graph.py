"""Grafo jerárquico. Las decisiones del supervisor determinan el siguiente especialista."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from langchain_core.messages import AIMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from app.hitl import human_approval, publish_report
from app.observability import node_span
from app.orchestrator.agents.analyst_agent import analyze
from app.orchestrator.agents.research_agent import research
from app.orchestrator.agents.supervisor import supervise
from app.orchestrator.agents.synthesis import synthesize
from app.orchestrator.agents.validation import validate_contributions
from app.orchestrator.config import Settings
from app.orchestrator.models import StructuredModel
from app.orchestrator.state import Contribution, Decision, OrchestratorState, latest
from app.rag import HybridRetriever


class ProductionState(OrchestratorState):
    job_id: str
    operation: str
    human_decision: str
    report_path: str
    previous_context: str


type OrchestratorGraph = CompiledStateGraph[ProductionState, None, ProductionState, ProductionState]


def supervisor_route(
    state: OrchestratorState,
) -> Literal["researcher", "analyst", "validation", "stop"]:
    if state["next_agent"] == "synthesize":
        return "validation"
    return state["next_agent"]


def validation_route(state: OrchestratorState) -> Literal["synthesize", "supervisor"]:
    return "synthesize" if state["approved"] else "supervisor"


def build_graph(
    model: StructuredModel,
    settings: Settings,
    checkpointer: BaseCheckpointSaver,
    reports_dir: Path,
    retriever: HybridRetriever,
) -> OrchestratorGraph:
    async def supervisor_node(state: OrchestratorState) -> dict[str, Any]:
        decision = await supervise(state, model)
        if state["delegations"] >= settings.max_delegations and decision.next_agent in {
            "researcher",
            "analyst",
        }:
            decision = Decision(
                next_agent="stop",
                instruction="Informar tarea incompleta.",
                reason="Se agotó el límite de delegaciones sin evidencia suficiente.",
            )
        return {
            "next_agent": decision.next_agent,
            "instruction": decision.instruction,
            "decisions": [decision],
            "approved": False,
        }

    async def research_node(state: OrchestratorState) -> dict[str, Any]:
        try:
            contribution = await research(state, model, retriever)
        except Exception as error:
            contribution = Contribution(
                agent="researcher",
                revision=1 + sum(c.agent == "researcher" for c in state["contributions"]),
                instruction=state["instruction"],
                tool_name="buscar_fuentes",
                tool_args={},
                error=type(error).__name__,
            )
        return {"contributions": [contribution], "delegations": state["delegations"] + 1}

    async def analyst_node(state: OrchestratorState) -> dict[str, Any]:
        try:
            contribution = await analyze(state, model, settings.data_dir)
        except Exception as error:
            evidence = latest(state, "researcher")
            contribution = Contribution(
                agent="analyst",
                revision=1 + sum(c.agent == "analyst" for c in state["contributions"]),
                instruction=state["instruction"],
                based_on_revision=evidence.revision if evidence else None,
                tool_name="comparar_metricas",
                tool_args={},
                error=type(error).__name__,
            )
        return {"contributions": [contribution], "delegations": state["delegations"] + 1}

    async def validation_node(state: OrchestratorState) -> dict[str, Any]:
        feedback = validate_contributions(state)
        return {"approved": not feedback, "validation_feedback": feedback}

    async def synthesis_node(state: OrchestratorState) -> dict[str, Any]:
        answer = await synthesize(state, model)
        return {
            "final_answer": answer,
            "status": "complete",
            "messages": [AIMessage(content=answer, name="synthesis")],
        }

    async def stop_node(state: OrchestratorState) -> dict[str, Any]:
        answer = "No se pudo completar la investigación. " + state["decisions"][-1].reason
        return {
            "status": "incomplete",
            "final_answer": answer,
            "messages": [AIMessage(content=answer, name="supervisor")],
        }

    async def approval_node(state: ProductionState) -> dict:
        return await human_approval(state)

    async def publish_node(state: ProductionState) -> dict:
        return await publish_report(state, reports_dir)

    async def rejected_node(state: ProductionState) -> dict:
        return {"status": "incomplete", "final_answer": "Publicación rechazada por el revisor."}

    def approval_route(state: ProductionState) -> Literal["publish", "rejected"]:
        return "rejected" if state["human_decision"] == "rejected" else "publish"

    graph = StateGraph(ProductionState)
    for name, node in (
        ("supervisor", supervisor_node),
        ("researcher", research_node),
        ("analyst", analyst_node),
        ("validation", validation_node),
        ("synthesize", synthesis_node),
        ("stop", stop_node),
        ("human_approval", approval_node),
        ("publish", publish_node),
        ("rejected", rejected_node),
    ):
        graph.add_node(name, node_span(name, node))
    graph.add_edge(START, "supervisor")
    graph.add_conditional_edges("supervisor", supervisor_route)
    graph.add_edge("researcher", "supervisor")
    graph.add_edge("analyst", "supervisor")
    graph.add_conditional_edges("validation", validation_route)
    graph.add_edge("synthesize", "human_approval")
    graph.add_conditional_edges("human_approval", approval_route)
    graph.add_edge("publish", END)
    graph.add_edge("rejected", END)
    graph.add_edge("stop", END)
    return graph.compile(checkpointer=checkpointer)
