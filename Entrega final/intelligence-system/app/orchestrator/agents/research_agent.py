"""Investigador: recibe una subtarea y sólo puede buscar fuentes."""

from __future__ import annotations

from app.orchestrator.models import StructuredModel
from app.orchestrator.state import Contribution, OrchestratorState, ResearchPlan, Source
from app.orchestrator.tools import research_tools
from app.rag import HybridRetriever


async def research(
    state: OrchestratorState, model: StructuredModel, retriever: HybridRetriever
) -> Contribution:
    revision = 1 + sum(c.agent == "researcher" for c in state["contributions"])
    plan = await model.generate(
        ResearchPlan,
        "Sos el investigador de recuperación RAG. Elegí una consulta corta para buscar fuentes "
        "sobre la subtarea. Para comparar métodos incluí evaluación o métricas además de términos "
        "técnicos. No respondas la pregunta ni hagas cálculos. Devolvé el esquema JSON.",
        {
            "instruction": state["instruction"],
            "feedback": state["validation_feedback"],
            "previous_context": state.get("previous_context", ""),
        },
        role="researcher",
    )
    tool = research_tools(retriever)[0]
    result = await tool.ainvoke({"query": plan.query})
    sources = [Source.model_validate(source) for source in result["sources"]]
    return Contribution(
        agent="researcher",
        revision=revision,
        instruction=state["instruction"],
        sources=sources,
        tool_name=tool.name,
        tool_args={"query": plan.query},
        error=None
        if sources
        else "La consulta no encontró fuentes; reformular o pedir aclaración.",
    )
