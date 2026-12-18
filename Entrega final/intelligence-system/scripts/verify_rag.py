"""Prueba el encoder real y la recuperación, independiente de los dobles de tests."""

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.config import load_settings  # noqa: E402
from app.rag import HybridRetriever, SearchInput  # noqa: E402


async def main():
    retriever = HybridRetriever(load_settings())
    await retriever.prepare()
    results = {}
    for query in [
        "semántica híbrida RRF evaluación métricas modulo4",
        "FastAPI asincronía event loop",
        "zxqvplkj 9988 ajzxxx",
    ]:
        output = await retriever.search(SearchInput(query=query))
        results[query] = output.model_dump()
        print(query, [s.source_id for s in output.sources], flush=True)
    assert any(s["dataset_id"] for s in next(iter(results.values()))["sources"])
    assert not results["zxqvplkj 9988 ajzxxx"]["sources"]
    path = ROOT / "artifacts/rag_real.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
