"""Síntesis final con citas restringidas y tabla calculada fuera del LLM."""

from __future__ import annotations

from app.orchestrator.models import StructuredModel
from app.orchestrator.state import OrchestratorState, Synthesis, latest


async def synthesize(state: OrchestratorState, model: StructuredModel) -> str:
    research = latest(state, "researcher")
    analyst = latest(state, "analyst")
    if research is None or analyst is None or analyst.analysis is None or not state["approved"]:
        raise ValueError("La síntesis requiere dos aportes aprobados.")
    report = analyst.analysis
    allowed = {s.source_id for s in research.sources}
    required = [
        next(s.source_id for s in research.sources if s.dataset_id is None),
        report.source_id,
    ]
    schema = Synthesis.model_json_schema()
    schema["properties"]["citations"]["items"]["enum"] = sorted(allowed)
    response = await model.generate(
        Synthesis,
        "Integrá investigación y análisis en español. En explanation explicá SOLAMENTE "
        "la diferencia conceptual: semántica usa embeddings; híbrida fusiona rankings de "
        "búsqueda semántica y léxica mediante RRF. "
        "No describas allí los resultados del experimento. "
        "En recommendation respondé sobre la comparación candidate contra baseline solicitada. "
        "Si quality_equal=true, "
        "reconocé el empate de calidad en este experimento; no afirmes que hybrid mejora las "
        "métricas medias. No atribuyas significancia a la latencia. Incluí limitaciones. "
        "El análisis recibido contiene una conclusión cualitativa; la tabla exacta se agregará "
        "después con Python. No inventes cifras ni redactes porcentajes o latencias. "
        "Usá 'búsqueda léxica' para referirte al método de palabras clave. Citá sólo IDs recibidos "
        "e incluí tanto la fuente técnica como la del dataset. El campo citations debe "
        "contener exactamente los IDs de required_citations, no títulos ni URLs. "
        "No inventes referencias. Usá pocos párrafos breves.",
        {
            "objective": state["objective"],
            "previous_context": state.get("previous_context", ""),
            "sources": [s.model_dump() for s in research.sources],
            "analysis": {
                "candidate": report.candidate,
                "baseline": report.baseline,
                "quality_equal": report.quality_equal,
                "limitations": report.limitations,
                "source_id": report.source_id,
            },
            "required_citations": required,
        },
        role="synthesis",
        response_schema=schema,
    )
    if (
        set(response.citations) - allowed
        or report.source_id not in response.citations
        or not any(
            s.dataset_id is None and s.source_id in response.citations for s in research.sources
        )
    ):
        raise ValueError("La síntesis no citó evidencia técnica y cuantitativa válida.")
    table = ["| Método | Precision@5 | Recall@5 | Latencia media (ms) |", "|---|---:|---:|---:|"]
    table.extend(
        f"| {m.method} | {m.precision_at_5:.4f} | {m.recall_at_5:.4f} | {m.latency_ms:.2f} |"
        for m in report.methods
    )
    references = "\n".join(
        f"- [{s.source_id}]({s.reference})"
        for s in research.sources
        if s.source_id in response.citations
    )
    verdict = (
        "La calidad media empata en este dataset. "
        if report.quality_equal
        else "Las diferencias corresponden únicamente a este dataset. "
    )
    return (
        response.explanation
        + "\n\n"
        + "\n".join(table)
        + "\n\n"
        + verdict
        + response.recommendation
        + "\n\nLimitaciones: "
        + " ".join(report.limitations)
        + "\n\nFuentes:\n"
        + references
    )
