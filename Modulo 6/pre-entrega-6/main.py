"""CLI y ejecución reutilizable desde el notebook, con traza de delegaciones pública."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage
from langsmith import tracing_context

from config import BASE_DIR, Settings, load_settings
from graph import build_graph
from knowledge import initialize_knowledge
from models import LiveModel, StructuredModel
from state import OrchestratorState

DEMO_QUESTION = (
    "Investigá la diferencia entre búsqueda semántica e híbrida RRF. Usá el dataset de "
    "evaluación del módulo 4 para comparar hybrid contra semantic en Precision@5, "
    "Recall@5 y latencia. Recomendá si conviene adoptar el híbrido y explicá las limitaciones."
)


async def run_orchestration(
    question: str,
    settings: Settings,
    *,
    model: StructuredModel | None = None,
    mode: str | None = None,
) -> dict[str, Any]:
    if not question.strip() or len(question) > 3500:
        raise ValueError("La consulta debe tener entre 1 y 3500 caracteres.")
    active_model = model if model is not None else LiveModel(settings)
    if model is not None and mode is None:
        raise ValueError("Un modelo inyectado requiere identificar explícitamente el modo.")
    await initialize_knowledge(settings.data_dir, settings.storage_dir / "knowledge.sqlite")
    graph = build_graph(active_model, settings)
    initial: OrchestratorState = {
        "messages": [HumanMessage(content=question)],
        "objective": question,
        "next_agent": "researcher",
        "instruction": "",
        "decisions": [],
        "contributions": [],
        "delegations": 0,
        "validation_feedback": [],
        "approved": False,
        "status": "running",
        "final_answer": "",
    }
    events: list[dict[str, Any]] = []
    final: dict[str, Any] = {}
    with tracing_context(enabled=False):
        async for updates in graph.astream(
            initial, {"recursion_limit": settings.recursion_limit}, stream_mode="updates"
        ):
            for node, delta in updates.items():
                event: dict[str, Any] = {"node": node}
                if "decisions" in delta:
                    event["decision"] = delta["decisions"][0].model_dump()
                if "contributions" in delta:
                    event["contribution"] = delta["contributions"][0].model_dump()
                if "validation_feedback" in delta:
                    event.update(approved=delta["approved"], feedback=delta["validation_feedback"])
                if "final_answer" in delta:
                    event.update(final_answer=delta["final_answer"], status=delta["status"])
                    final = delta
                events.append(event)
                print(f"→ {node}", flush=True)
    calls = active_model.calls if isinstance(active_model, LiveModel) else []
    usages = [call["usage"] for call in calls if call.get("usage")]
    usage_summary = {
        "calls_with_usage": len(usages),
        "input_tokens": sum(usage["input_tokens"] for usage in usages),
        "output_tokens": sum(usage["output_tokens"] for usage in usages),
        "all_calls_reported_usage": len(usages) == len(calls) and bool(calls),
    }
    return {
        "schema_version": 1,
        "created_at": datetime.now(UTC).isoformat(),
        "mode": mode or f"{settings.provider}_real",
        "objective": question,
        "model": settings.ollama_model if settings.provider == "ollama" else settings.openai_model,
        "status": final.get("status", "incomplete"),
        "answer": final.get("final_answer", ""),
        "events": events,
        "model_calls": calls,
        "token_usage": usage_summary,
        "limits": {
            "recursion_limit": settings.recursion_limit,
            "max_delegations": settings.max_delegations,
            "max_model_calls": settings.max_model_calls,
        },
        "mermaid": graph.get_graph().draw_mermaid(),
    }


async def save_trace(path: Path, trace: dict[str, Any]) -> None:
    def write() -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(trace, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    await asyncio.to_thread(write)


async def main() -> int:
    parser = argparse.ArgumentParser(description="Supervisor de investigación y análisis RAG.")
    parser.add_argument("question", nargs="?", default=DEMO_QUESTION)
    parser.add_argument("--trace", type=Path, default=BASE_DIR / "artifacts" / "last_run.json")
    args = parser.parse_args()
    trace = await run_orchestration(args.question, load_settings())
    await save_trace(args.trace, trace)
    print("\n" + trace["answer"])
    return 0 if trace["status"] == "complete" else 2


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except Exception as error:
        print(
            f"Ejecución incompleta ({type(error).__name__}). Revisá el backend local, "
            "la configuración y los límites; no se publica una síntesis exitosa.",
            file=sys.stderr,
        )
        sys.exit(1)
