"""Herramientas por rol. El analista sólo accede a datasets descubiertos por investigación."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
from pathlib import Path
from statistics import mean
from typing import Any

from langchain_core.tools import BaseTool, tool
from pydantic import BaseModel, ConfigDict, Field

from app.observability import node_span
from app.orchestrator.state import AnalysisReport, MethodMetrics, SearchMethod
from app.rag import HybridRetriever, SearchInput, SearchOutput

METHODS: tuple[SearchMethod, ...] = ("semantic", "bm25", "hybrid")


class AnalysisInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_id: str = Field(min_length=1, max_length=80)
    candidate: SearchMethod
    baseline: SearchMethod


class EvaluationRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question_id: str
    mode: SearchMethod
    retrieved_ids: list[str]
    precision_at_5: float = Field(ge=0, le=1, allow_inf_nan=False)
    recall_at_5: float = Field(ge=0, le=1, allow_inf_nan=False)
    latency_ms: float = Field(ge=0, allow_inf_nan=False)


async def calculate_report(
    path: Path, *, dataset_id: str, source_id: str, candidate: SearchMethod, baseline: SearchMethod
) -> AnalysisReport:
    content = await asyncio.to_thread(path.read_bytes)
    data = json.loads(content)
    if data.get("unit") != "chunk_id":
        raise ValueError("La unidad del dataset no es chunk_id.")
    rows = [EvaluationRow.model_validate(row) for row in data["rows"]]
    keys = [(row.question_id, row.mode) for row in rows]
    if not rows or len(set(keys)) != len(keys):
        raise ValueError("Dataset vacío o con mediciones duplicadas.")
    question_sets = {
        method: {r.question_id for r in rows if r.mode == method} for method in METHODS
    }
    if not question_sets["semantic"] or any(
        ids != question_sets["semantic"] for ids in question_sets.values()
    ):
        raise ValueError("Los métodos no fueron evaluados sobre las mismas preguntas.")
    summaries = [
        MethodMetrics(
            method=method,
            precision_at_5=mean(r.precision_at_5 for r in rows if r.mode == method),
            recall_at_5=mean(r.recall_at_5 for r in rows if r.mode == method),
            latency_ms=mean(r.latency_ms for r in rows if r.mode == method),
        )
        for method in METHODS
    ]
    indexed = {row.method: row for row in summaries}
    delta_p = indexed[candidate].precision_at_5 - indexed[baseline].precision_at_5
    delta_r = indexed[candidate].recall_at_5 - indexed[baseline].recall_at_5
    return AnalysisReport(
        dataset_id=dataset_id,
        dataset_sha256=hashlib.sha256(content).hexdigest(),
        source_id=source_id,
        questions=len(question_sets["semantic"]),
        methods=summaries,
        candidate=candidate,
        baseline=baseline,
        precision_delta=delta_p,
        recall_delta=delta_r,
        latency_delta_ms=indexed[candidate].latency_ms - indexed[baseline].latency_ms,
        quality_equal=math.isclose(delta_p, 0, abs_tol=1e-9)
        and math.isclose(delta_r, 0, abs_tol=1e-9),
        limitations=[
            "Sólo cinco preguntas del corpus de práctica; no generalizar.",
            "Latencia de una ejecución sin repeticiones estadísticas.",
            "La medición excluye inicialización y generación del LLM.",
        ],
    )


def research_tools(retriever: HybridRetriever) -> list[BaseTool]:
    @tool(args_schema=SearchInput)
    async def buscar_fuentes(query: str) -> dict[str, Any]:
        """Busca información técnica y datasets en el corpus local de recuperación RAG.

        Usá términos como semántica, híbrida, BM25, RRF, evaluación, métricas o modulo4.
        Devuelve fuentes con identificador, texto, referencia y dataset_id cuando corresponda.
        Combina embeddings E5 reales y BM25 mediante RRF sobre documentos locales.
        Devuelve chunks y metadatos trazables, sin consultar Internet ni Pinecone.
        No inventa fuentes si no encuentra coincidencias: reformulá o informá que faltan datos.
        """
        result = await retriever.search(SearchInput(query=query))
        return SearchOutput.model_validate(result).model_dump()

    return [buscar_fuentes]


def analysis_tools(data_dir: Path, allowed_datasets: dict[str, str]) -> list[BaseTool]:
    @tool(args_schema=AnalysisInput)
    @node_span("tool_comparar_metricas")
    async def comparar_metricas(
        dataset_id: str, candidate: SearchMethod, baseline: SearchMethod
    ) -> dict[str, Any]:
        """Compara métricas reales de una evaluación local descubierta por el investigador.

        Para modulo4-evaluacion calcula desde las filas originales promedios macro de
        Precision@5, Recall@5 y latencia de semantic, bm25 y hybrid. Informa diferencias
        candidate menos baseline, tamaño de muestra y limitaciones. No toma promedios del LLM.
        Sólo acepta datasets presentes en las fuentes recibidas; no permite rutas o Python libre.
        No usa una latencia aislada como prueba estadística de superioridad.
        """
        if dataset_id not in allowed_datasets or dataset_id != "modulo4-evaluacion":
            raise ValueError("Dataset no autorizado por la investigación.")
        report = await calculate_report(
            data_dir / "evaluation_modulo4.json",
            dataset_id=dataset_id,
            source_id=allowed_datasets[dataset_id],
            candidate=candidate,
            baseline=baseline,
        )
        return report.model_dump()

    return [comparar_metricas]
