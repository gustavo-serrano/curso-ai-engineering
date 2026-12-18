"""RAG híbrido local: E5 real, BM25, RRF y metadatos persistidos con aiosqlite."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import re
from typing import Protocol

import aiosqlite
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pydantic import Field
from rank_bm25 import BM25Okapi

from app.config import ROOT, Settings
from app.observability import node_span
from app.orchestrator.state import Contract, Source


class SearchInput(Contract):
    query: str = Field(min_length=1, max_length=500)


class RetrievedChunk(Contract):
    chunk_id: str
    source: Source
    cosine: float = Field(ge=-1.001, le=1.001, allow_inf_nan=False)
    bm25: float = Field(allow_inf_nan=False)
    rrf_score: float = Field(ge=0, allow_inf_nan=False)


class SearchOutput(Contract):
    sources: list[Source]
    hits: list[RetrievedChunk]
    corpus_version: str
    strategy: str = "e5+bm25+rrf"


class Embedder(Protocol):
    def encode(self, texts: list[str], *, query: bool = False) -> list[list[float]]: ...
    def tokens(self, text: str) -> int: ...


class E5Embedder:
    def __init__(self, settings: Settings):
        os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
        os.environ.setdefault("HF_HUB_DISABLE_IMPLICIT_TOKEN", "1")
        os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
        if settings.embedding_offline:
            os.environ["HF_HUB_OFFLINE"] = "1"
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(
            settings.embedding_model,
            revision=settings.embedding_revision,
            cache_folder=str(settings.embedding_cache_dir),
            device="cpu",
            trust_remote_code=False,
            local_files_only=settings.embedding_offline,
        )
        self.model.max_seq_length = min(512, self.model.max_seq_length)
        self.dimension = settings.embedding_dimension
        if self.model.get_embedding_dimension() != self.dimension:
            raise ValueError("La dimensión configurada no coincide con el encoder.")

    def tokens(self, text: str) -> int:
        return len(self.model.tokenizer.encode(text, add_special_tokens=True))

    def encode(self, texts: list[str], *, query: bool = False) -> list[list[float]]:
        prefixed = [("query: " if query else "passage: ") + text for text in texts]
        if any(self.tokens(text) > self.model.max_seq_length for text in prefixed):
            raise ValueError("Entrada de embedding demasiado larga; no se trunca.")
        vectors = self.model.encode(
            prefixed, normalize_embeddings=True, batch_size=8, show_progress_bar=False
        ).tolist()
        for vector in vectors:
            if len(vector) != self.dimension or any(not math.isfinite(v) for v in vector):
                raise ValueError("Embedding inválido.")
            if not math.isclose(sum(v * v for v in vector), 1, abs_tol=1e-4):
                raise ValueError("Embedding no normalizado.")
        return vectors


def words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower(), flags=re.UNICODE)


class HybridRetriever:
    def __init__(self, settings: Settings, *, embedder: Embedder | None = None):
        self.settings = settings
        self.path = settings.storage_dir / "rag.sqlite"
        self.embedder = embedder
        self.corpus_version: str | None = None
        self.lock = asyncio.Lock()

    async def prepare(self) -> None:
        async with self.lock:
            if self.embedder is None:
                self.embedder = await asyncio.to_thread(E5Embedder, self.settings)
            chunks, version = await asyncio.to_thread(self._chunks)
            self.corpus_version = version
            await asyncio.to_thread(self.path.parent.mkdir, parents=True, exist_ok=True)
            async with aiosqlite.connect(self.path) as db:
                await db.execute("CREATE TABLE IF NOT EXISTS manifest (version TEXT)")
                await db.execute(
                    "CREATE TABLE IF NOT EXISTS chunks "
                    "(id TEXT PRIMARY KEY, source TEXT NOT NULL, vector TEXT NOT NULL)"
                )
                row = await (await db.execute("SELECT version FROM manifest")).fetchone()
                if row and row[0] == version:
                    return
                vectors = await asyncio.to_thread(self.embedder.encode, [s.text for _, s in chunks])
                await db.execute("DELETE FROM chunks")
                await db.executemany(
                    "INSERT INTO chunks VALUES (?, ?, ?)",
                    [
                        (cid, source.model_dump_json(), json.dumps(v))
                        for (cid, source), v in zip(chunks, vectors, strict=True)
                    ],
                )
                await db.execute("DELETE FROM manifest")
                await db.execute("INSERT INTO manifest VALUES (?)", (version,))
                await db.commit()

    def _chunks(self) -> tuple[list[tuple[str, Source]], str]:
        assert self.embedder is not None
        sources = [
            Source.model_validate(s)
            for s in json.loads((ROOT / "data/sources.json").read_text(encoding="utf-8"))
        ]
        for path in sorted(self.settings.knowledge_dir.glob("*.md")):
            sources.append(
                Source(
                    source_id=path.stem,
                    title=path.stem,
                    text=path.read_text(encoding="utf-8"),
                    reference=f"data/knowledge/{path.name}",
                )
            )
        splitter = RecursiveCharacterTextSplitter(
            chunk_size=self.settings.chunk_tokens,
            chunk_overlap=30,
            length_function=self.embedder.tokens,
        )
        chunks = []
        for source in sources:
            for index, text in enumerate(splitter.split_text(source.text)):
                cid = (
                    source.source_id
                    + "-"
                    + str(index)
                    + "-"
                    + hashlib.sha256(text.encode()).hexdigest()[:12]
                )
                chunks.append((cid, source.model_copy(update={"text": text})))
        contract = {
            "chunks": [(cid, s.model_dump()) for cid, s in chunks],
            "model": self.settings.embedding_model,
            "revision": self.settings.embedding_revision,
            "dimension": self.settings.embedding_dimension,
            "tokens": self.settings.chunk_tokens,
        }
        return chunks, hashlib.sha256(json.dumps(contract, sort_keys=True).encode()).hexdigest()

    @node_span("rag_retrieval")
    async def search(self, request: SearchInput) -> SearchOutput:
        if not request.query.strip():
            raise ValueError("La consulta está vacía.")
        if self.embedder is None:
            raise RuntimeError("Inicializar RAG antes de consultar.")
        async with self.lock:
            query_vector = (
                await asyncio.to_thread(self.embedder.encode, [request.query], query=True)
            )[0]
        async with aiosqlite.connect(self.path) as db:
            rows = await (
                await db.execute("SELECT id, source, vector FROM chunks ORDER BY id")
            ).fetchall()
            manifest = await (await db.execute("SELECT version FROM manifest")).fetchone()
        if not manifest or manifest[0] != self.corpus_version:
            raise ValueError("El índice cambió; reiniciar el worker para cargar el contrato nuevo.")
        result = await asyncio.to_thread(self._rank, rows, query_vector, request.query)
        return SearchOutput(
            sources=[h.source for h in result], hits=result, corpus_version=manifest[0]
        )

    def _rank(self, rows: list, query_vector: list[float], query: str) -> list[RetrievedChunk]:
        sources = [Source.model_validate_json(row[1]) for row in rows]
        vectors = [json.loads(row[2]) for row in rows]
        cosine = [sum(a * b for a, b in zip(query_vector, v, strict=True)) for v in vectors]
        lexical = BM25Okapi([words(s.text) for s in sources]).get_scores(words(query)).tolist()
        semantic_order = sorted(range(len(rows)), key=lambda i: (-cosine[i], rows[i][0]))[:20]
        lexical_order = sorted(range(len(rows)), key=lambda i: (-lexical[i], rows[i][0]))[:20]
        scores: dict[int, float] = {}
        for ordering, eligible in (
            (semantic_order, [value >= self.settings.rag_min_cosine for value in cosine]),
            (lexical_order, [value > 0 for value in lexical]),
        ):
            for rank, index in enumerate(ordering, 1):
                if eligible[index]:
                    scores[index] = scores.get(index, 0) + 0.5 / (self.settings.rrf_k + rank)
        chosen = []
        seen = set()
        for index in sorted(scores, key=lambda i: (-scores[i], rows[i][0])):
            if sources[index].source_id in seen:
                continue
            seen.add(sources[index].source_id)
            chosen.append(
                RetrievedChunk(
                    chunk_id=rows[index][0],
                    source=sources[index],
                    cosine=cosine[index],
                    bm25=lexical[index],
                    rrf_score=scores[index],
                )
            )
            if len(chosen) >= self.settings.rag_top_k:
                break
        return chosen
