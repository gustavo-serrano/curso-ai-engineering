"""Demostración con OpenAI real: consultas múltiples, error y memoria en SQLite."""

from __future__ import annotations

import asyncio
import json
import sys
from uuid import uuid4

from agent import agent_session
from config import BASE_DIR, load_settings
from execution import run_config, run_turn, save_trace


async def main() -> None:
    settings = load_settings()
    thread_id = f"demo-{uuid4().hex[:12]}"
    traces = []
    # Mínimo dos llamadas dependientes: resumen -> detalle del ID obtenido.
    async with agent_session(settings) as graph:
        trace = await run_turn(
            graph,
            "¿Cuántos pedidos tuvo el cliente 102, cuál fue el total "
            "y en qué estado está el último?",
            thread_id=thread_id,
            recursion_limit=settings.recursion_limit,
        )
        await save_trace(BASE_DIR / "artifacts" / "multistep_real.json", trace)
        if trace["tool_calls_count"] < 2:
            raise ValueError("La ejecución no demostró dos llamadas a herramientas.")
        traces.append(trace)

    # Se cierra y reabre el checkpointer, como al ejecutar la CLI en procesos separados.
    async with agent_session(settings) as graph:
        snapshot = await graph.aget_state(run_config(thread_id, settings.recursion_limit))
        if not snapshot.values.get("messages"):
            raise ValueError("No se recuperó la conversación desde SQLite.")
        trace = await run_turn(
            graph,
            "¿Y qué fecha tuvo el último pedido de ese cliente?",
            thread_id=thread_id,
            recursion_limit=settings.recursion_limit,
        )
        await save_trace(BASE_DIR / "artifacts" / "memoria_real.json", trace)
        traces.append(trace)

        # El ID inexistente permite observar un error y la corrección autónoma posterior.
        trace = await run_turn(
            graph,
            "Me pasaron el pedido P-9999 del cliente 102. Consultá primero ese ID; "
            "si no existe, buscá el último pedido real de ese cliente y decime su estado.",
            thread_id=f"{thread_id}-error",
            recursion_limit=settings.recursion_limit,
        )
        await save_trace(BASE_DIR / "artifacts" / "recuperacion_real.json", trace)
        observations = [
            json.loads(event["content"]) for event in trace["events"] if event["role"] == "tool"
        ]
        if not any(
            observation.get("error", {}).get("code") == "PEDIDO_NO_ENCONTRADO"
            for observation in observations
        ) or not any(
            observation.get("pedido_id") == "P-1003" and observation.get("ok")
            for observation in observations
        ):
            raise ValueError("La ejecución no demostró el error y su recuperación.")
        traces.append(trace)
    for trace in traces:
        print(f"{trace['thread_id']}: {trace['answer']} ({trace['tool_calls_count']} herramientas)")
    print("Trazas en artifacts/. Revisalas antes de copiar una a examples/ para publicar.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as error:
        print(
            f"Demo incompleta ({type(error).__name__}). Revisá configuración, saldo "
            "y las trazas que hayan llegado a guardarse.",
            file=sys.stderr,
        )
        sys.exit(1)
