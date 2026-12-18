"""Analista: recibe evidencias seleccionadas, sin acceso al historial de otros roles."""

from __future__ import annotations

from pathlib import Path

from app.orchestrator.models import StructuredModel
from app.orchestrator.state import (
    AnalysisPlan,
    AnalysisReport,
    Contribution,
    OrchestratorState,
    latest,
)
from app.orchestrator.tools import analysis_tools


async def analyze(state: OrchestratorState, model: StructuredModel, data_dir: Path) -> Contribution:
    revision = 1 + sum(c.agent == "analyst" for c in state["contributions"])
    evidence = latest(state, "researcher")
    if evidence is None:
        raise ValueError("El analista necesita una contribución de investigación.")
    datasets = {
        source.dataset_id: source.source_id for source in evidence.sources if source.dataset_id
    }
    schema = AnalysisPlan.model_json_schema()
    schema["properties"]["dataset_id"]["enum"] = sorted(datasets)
    plan = await model.generate(
        AnalysisPlan,
        "Sos el analista cuantitativo. Elegí exclusivamente un dataset de la lista recibida. "
        "Mapeo de nombres: búsqueda semántica=semantic, híbrida=hybrid, léxica=bm25. "
        "candidate es el método propuesto y baseline la referencia para comparar. "
        "Leé question para conservar los métodos solicitados aunque la subtarea sea breve. "
        "Ejemplo: comparar hybrid contra semantic implica candidate=hybrid y baseline=semantic. "
        'Ejemplo de JSON: {"dataset_id":"modulo4-evaluacion",'
        '"candidate":"hybrid","baseline":"semantic"}. '
        "No elijas bm25 cuando la pregunta pide comparar híbrida contra semántica. "
        "No calcules cifras; la herramienta hará los cálculos exactos.",
        {
            "question": state["objective"],
            "instruction": state["instruction"],
            "available_datasets": datasets,
            "feedback": state["validation_feedback"],
        },
        role="analyst",
        response_schema=schema,
    )
    tool = analysis_tools(data_dir, datasets)[0]
    result = await tool.ainvoke(plan.model_dump())
    return Contribution(
        agent="analyst",
        revision=revision,
        based_on_revision=evidence.revision,
        instruction=state["instruction"],
        analysis=AnalysisReport.model_validate(result),
        tool_name=tool.name,
        tool_args=plan.model_dump(),
    )
