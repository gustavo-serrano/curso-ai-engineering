"""Comprobaciones de suficiencia que el supervisor no puede omitir."""

from __future__ import annotations

from app.orchestrator.state import OrchestratorState, latest


def validate_contributions(state: OrchestratorState) -> list[str]:
    feedback = []
    research = latest(state, "researcher")
    analyst = latest(state, "analyst")
    if research is None or research.error or not research.sources:
        feedback.append("researcher: falta una investigación exitosa con fuentes.")
    elif not any(s.dataset_id for s in research.sources):
        feedback.append("researcher: falta descubrir un dataset cuantitativo.")
    elif not any(s.dataset_id is None for s in research.sources):
        feedback.append("researcher: falta una fuente técnica además del dataset.")
    if analyst is None or analyst.error or analyst.analysis is None:
        feedback.append("analyst: faltan cálculos válidos sobre las fuentes investigadas.")
    elif research is not None:
        if analyst.based_on_revision != research.revision:
            feedback.append(
                "analyst: su análisis quedó obsoleto; usar la revisión nueva de investigación."
            )
        allowed = {s.dataset_id: s.source_id for s in research.sources if s.dataset_id}
        if allowed.get(analyst.analysis.dataset_id) != analyst.analysis.source_id:
            feedback.append("analyst: la procedencia del dataset no coincide con investigación.")
        if analyst.analysis.candidate == analyst.analysis.baseline:
            feedback.append("analyst: candidato y referencia deben ser métodos distintos.")
    return feedback
