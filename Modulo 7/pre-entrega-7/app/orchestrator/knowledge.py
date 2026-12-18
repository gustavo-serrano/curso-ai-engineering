"""Búsqueda local SQLite FTS5: corpus didáctico congelado, sin servicios externos."""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

import aiosqlite

from app.orchestrator.state import Source


async def initialize_knowledge(data_dir: Path, db_path: Path) -> None:
    raw = await asyncio.to_thread((data_dir / "sources.json").read_text, encoding="utf-8")
    sources = [Source.model_validate(item) for item in json.loads(raw)]
    if len({source.source_id for source in sources}) != len(sources):
        raise ValueError("El corpus tiene identificadores duplicados.")
    db_path.parent.mkdir(parents=True, exist_ok=True)
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS sources USING fts5("
            "source_id UNINDEXED, title, text, reference UNINDEXED, dataset_id UNINDEXED)"
        )
        await db.execute("DELETE FROM sources")
        await db.executemany(
            "INSERT INTO sources VALUES (?, ?, ?, ?, ?)",
            [(s.source_id, s.title, s.text, s.reference, s.dataset_id) for s in sources],
        )
        await db.commit()


async def search(db_path: Path, query: str) -> list[Source]:
    # La consulta FTS se construye con tokens entre comillas; no acepta operadores arbitrarios.
    terms = list(dict.fromkeys(re.findall(r"\w+", query.casefold())))[:20]
    if not terms:
        return []
    expression = " OR ".join(f'"{term}"' for term in terms)
    async with aiosqlite.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            "SELECT source_id,title,text,reference,dataset_id FROM sources "
            "WHERE sources MATCH ? ORDER BY rank LIMIT 4",
            (expression,),
        ) as cur:
            rows = await cur.fetchall()
    return [Source.model_validate(dict(row)) for row in rows]
