"""Auxiliar invocado por pytest en dos procesos independientes; sólo modelo guionado."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from config import Settings  # noqa: E402
from tests.scenarios import memory, multistep  # noqa: E402


async def main() -> None:
    settings = Settings(storage_dir=Path(sys.argv[1]))
    if sys.argv[2] == "write":
        await multistep(settings)
    else:
        await memory(settings)
    print("OK: memoria SQLite, modelo simulado")


if __name__ == "__main__":
    asyncio.run(main())
