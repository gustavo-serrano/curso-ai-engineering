"""CLI real: python main.py 'consulta' --thread-id cursada-5."""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from langgraph.errors import GraphRecursionError

from agent import agent_session
from config import load_settings
from execution import run_turn, save_trace


async def main() -> None:
    parser = argparse.ArgumentParser(description="Agente de pedidos con memoria persistente.")
    parser.add_argument("question")
    parser.add_argument(
        "--thread-id", required=True, help="Mismo ID para continuar; otro para aislar."
    )
    parser.add_argument(
        "--trace", type=Path, help="Guardar acciones y resultados en un JSON local."
    )
    args = parser.parse_args()
    settings = load_settings()
    async with agent_session(settings) as graph:
        trace = await run_turn(
            graph, args.question, thread_id=args.thread_id, recursion_limit=settings.recursion_limit
        )
    if args.trace:
        await save_trace(args.trace, trace)
    print(trace["answer"])


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except GraphRecursionError:
        print(
            "Se alcanzó el límite de pasos. No hay respuesta final; reformulá la consulta.",
            file=sys.stderr,
        )
        sys.exit(2)
    except Exception as error:
        # No exponer tokens ni cuerpos HTTP. El nombre de la clase alcanza para diagnóstico.
        print(
            f"No se completó la consulta ({type(error).__name__}). "
            "Revisá .env, conectividad, saldo y longitud de la consulta.",
            file=sys.stderr,
        )
        sys.exit(1)
