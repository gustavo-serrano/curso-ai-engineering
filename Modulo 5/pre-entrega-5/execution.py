"""Invocación acotada y trazas locales de acciones y observaciones públicas."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langsmith import tracing_context

from agent import AgentGraph


def run_config(thread_id: str, recursion_limit: int) -> RunnableConfig:
    if not thread_id.strip():
        raise ValueError("thread_id no puede estar vacío.")
    if not 2 <= recursion_limit <= 50:
        raise ValueError("recursion_limit debe estar entre 2 y 50.")
    return {"configurable": {"thread_id": thread_id}, "recursion_limit": recursion_limit}


def public_message(message: BaseMessage) -> dict[str, Any]:
    """Exporta únicamente texto, acciones y observaciones; excluye metadatos del proveedor."""
    record: dict[str, Any] = {"role": message.type, "content": message.text}
    if isinstance(message, AIMessage) and message.tool_calls:
        record["tool_calls"] = [
            {"id": call["id"], "name": call["name"], "args": call["args"]}
            for call in message.tool_calls
        ]
    if isinstance(message, ToolMessage):
        record.update(tool_call_id=message.tool_call_id, name=message.name, status=message.status)
    return record


async def run_turn(
    graph: AgentGraph,
    question: str,
    *,
    thread_id: str,
    recursion_limit: int = 10,
    mode: str = "openai_real",
) -> dict[str, Any]:
    if not question.strip():
        raise ValueError("La consulta no puede estar vacía.")
    config = run_config(thread_id, recursion_limit)
    snapshot = await graph.aget_state(config)
    if snapshot.next:
        raise ValueError(
            "El hilo tiene una ejecución inconclusa. Usá otro thread_id para una consulta nueva."
        )
    trace: dict[str, Any] = {
        "schema_version": 1,
        "created_at": datetime.now(UTC).isoformat(),
        "mode": mode,
        "thread_id": thread_id,
        "recursion_limit": recursion_limit,
        "events": [{"node": "input", **public_message(HumanMessage(content=question))}],
        "completed": False,
    }
    # El acumulador sólo observa eventos. No elige herramientas ni altera su orden.
    with tracing_context(enabled=False):
        async for update in graph.astream(
            {"messages": [HumanMessage(content=question)]}, config, stream_mode="updates"
        ):
            for node, delta in update.items():
                for message in delta.get("messages", []):
                    if isinstance(message, (AIMessage, ToolMessage)):
                        trace["events"].append({"node": node, **public_message(message)})
    final = trace["events"][-1]
    if final["role"] != "ai" or final.get("tool_calls") or not final["content"].strip():
        raise ValueError("El grafo no produjo una respuesta final completa.")
    trace["completed"] = True
    trace["tool_calls_count"] = sum(len(e.get("tool_calls", [])) for e in trace["events"])
    trace["answer"] = final["content"]
    return trace


async def save_trace(path: Path, trace: dict[str, Any]) -> None:
    def write() -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(trace, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    await asyncio.to_thread(write)
