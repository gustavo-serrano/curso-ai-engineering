"""Genera trazas SIMULADAS: modelo guionado, herramientas y checkpointer SQLite reales."""

from __future__ import annotations

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from config import BASE_DIR, Settings
from execution import save_trace
from tests.scenarios import memory, multistep, recovery


async def main() -> None:
    with TemporaryDirectory(prefix="coder-modulo5-") as temporary:
        settings = Settings(storage_dir=Path(temporary))
        for name, scenario in (
            ("multistep_simulado", multistep),
            ("memoria_simulada", memory),
            ("recuperacion_simulada", recovery),
        ):
            trace = await scenario(settings)
            await save_trace(BASE_DIR / "examples" / f"{name}.json", trace)
            print(f"{name}: {trace['tool_calls_count']} llamadas; {trace['answer']}")
    print("Sin LLM ni API: estas trazas no acreditan autonomía del modelo.")


if __name__ == "__main__":
    asyncio.run(main())
