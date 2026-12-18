"""Doble guionado; nunca se utiliza como backend de la aplicación."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class ScriptedModel:
    def __init__(self, script: list[tuple[str, dict[str, Any]]]) -> None:
        self.script = iter(script)
        self.inputs: list[tuple[str, dict[str, Any]]] = []

    async def generate[T: BaseModel](
        self,
        schema: type[T],
        system: str,
        payload: dict[str, Any],
        *,
        role: str,
        response_schema: dict[str, Any] | None = None,
    ) -> T:
        expected, response = next(self.script)
        assert role == expected
        self.inputs.append((role, payload))
        return schema.model_validate(response)


def decision(
    next_agent: str, instruction: str = "Investigar y comparar hybrid contra semantic."
) -> tuple:
    return (
        "supervisor",
        {
            "next_agent": next_agent,
            "instruction": instruction,
            "reason": "Delegación de prueba identificada como simulada.",
        },
    )


def research_step(query: str = "semántica híbrida evaluación métricas") -> tuple:
    return ("researcher", {"query": query})


def analysis_step(dataset_id: str = "modulo4-evaluacion") -> tuple:
    return ("analyst", {"dataset_id": dataset_id, "candidate": "hybrid", "baseline": "semantic"})


def synthesis_step(citations: list[str] | None = None) -> tuple:
    return (
        "synthesis",
        {
            "explanation": "La búsqueda semántica usa embeddings; la híbrida combina rankings "
            "semánticos y léxicos mediante RRF.",
            "recommendation": "La calidad media empata en este conjunto. Ampliar el Golden Set "
            "antes de elegir una estrategia para producción.",
            "citations": citations
            if citations is not None
            else ["tecnica-recuperacion", "experimento-modulo4"],
        },
    )


def successful_script() -> list:
    return [
        decision("researcher"),
        research_step(),
        decision("analyst"),
        analysis_step(),
        decision("synthesize"),
        synthesis_step(),
    ]
