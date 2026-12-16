"""Base didáctica de pedidos: datos ficticios, importes enteros en centavos ARS."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import aiosqlite

CLIENTS: tuple[tuple[int, str, str], ...] = (
    (102, "Ana López", "ana lópez"),
    (103, "Bruno Díaz", "bruno díaz"),
    (104, "Ana Torres", "ana torres"),
    (105, "Carla Ruiz", "carla ruiz"),
)
ORDERS: tuple[tuple[str, int, str, int, str], ...] = (
    ("P-1001", 102, "2026-12-01", 450000, "entregado"),
    ("P-1002", 102, "2026-12-08", 600000, "entregado"),
    ("P-1003", 102, "2026-12-14", 400000, "enviado"),
    ("P-2001", 103, "2026-12-10", 800000, "preparando"),
    ("P-3001", 104, "2026-12-11", 200000, "entregado"),
)


async def initialize_database(path: Path) -> None:
    """Crea la base de práctica y siembra registros idempotentes, sin borrar datos."""
    path.parent.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(path) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS clientes (
                id INTEGER PRIMARY KEY, nombre TEXT NOT NULL, normalizado TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS pedidos (
                id TEXT PRIMARY KEY, cliente_id INTEGER NOT NULL REFERENCES clientes(id),
                fecha TEXT NOT NULL, total_centavos INTEGER NOT NULL CHECK(total_centavos >= 0),
                estado TEXT NOT NULL
            );
        """)
        await db.executemany("INSERT OR IGNORE INTO clientes VALUES (?, ?, ?)", CLIENTS)
        await db.executemany("INSERT OR IGNORE INTO pedidos VALUES (?, ?, ?, ?, ?)", ORDERS)
        await db.commit()


@asynccontextmanager
async def read_database(path: Path) -> AsyncIterator[aiosqlite.Connection]:
    """Abre únicamente la base existente, en modo de solo lectura."""
    async with aiosqlite.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = aiosqlite.Row
        yield db
