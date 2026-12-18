import asyncio

import pytest
from pydantic import ValidationError

from app.orchestrator.tools import analysis_tools, research_tools
from app.rag import HybridRetriever, SearchInput, SearchOutput
from tests.conftest import TinyEmbedder
from tests.test_api import settings


def test_rag_persists_provenance_deduplicates_and_reopens(tmp_path):
    async def scenario():
        config = settings(tmp_path)
        first = HybridRetriever(config, embedder=TinyEmbedder())
        await first.prepare()
        output = await first.search(SearchInput(query="RRF semántica híbrida evaluación métricas"))
        assert output.hits and any(s.dataset_id for s in output.sources)
        assert len({h.source.source_id for h in output.hits}) == len(output.hits)
        assert all(h.chunk_id and h.source.reference and h.rrf_score > 0 for h in output.hits)
        reopened = HybridRetriever(config, embedder=TinyEmbedder())
        await reopened.prepare()
        again = await reopened.search(
            SearchInput(query="RRF semántica híbrida evaluación métricas")
        )
        assert again == output
        result = await research_tools(reopened)[0].ainvoke({"query": "RRF evaluación métricas"})
        assert SearchOutput.model_validate(result).corpus_version == output.corpus_version

    asyncio.run(scenario())


def test_tool_inputs_and_dataset_access_are_validated(tmp_path):
    async def scenario():
        tool = analysis_tools(tmp_path, {})[0]
        with pytest.raises(ValidationError):
            await tool.ainvoke(
                {"dataset_id": "x", "candidate": "inventado", "baseline": "semantic"}
            )
        with pytest.raises(ValueError, match="autorizado"):
            await tool.ainvoke(
                {"dataset_id": "../../private", "candidate": "hybrid", "baseline": "semantic"}
            )
        with pytest.raises(ValidationError):
            SearchInput(query="")

    asyncio.run(scenario())


def test_old_retriever_rejects_a_replaced_index_contract(tmp_path):
    async def scenario():
        config = settings(tmp_path)
        old = HybridRetriever(config, embedder=TinyEmbedder())
        await old.prepare()
        changed = HybridRetriever(
            config.model_copy(update={"chunk_tokens": 300}), embedder=TinyEmbedder()
        )
        await changed.prepare()
        with pytest.raises(ValueError, match="índice cambió"):
            await old.search(SearchInput(query="RRF evaluación"))

    asyncio.run(scenario())
