"""BM25 + Pinecone nativo con EnsembleRetriever y weighted RRF."""
import re
from typing import Any
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from langchain_community.retrievers import BM25Retriever
from langchain_classic.retrievers import EnsembleRetriever
from pydantic import ConfigDict
from ingest import retry
from embeddings import validate_vector


def lexical_tokens(text):
    # Conserva nombres como asyncio.to_thread, pg_dump y /health; sin stemming.
    return re.findall(r'[\w./:-]+', text.casefold(), re.UNICODE)


def unique(documents, k):
    result, seen = [], set()
    for doc in documents:
        id_ = doc.metadata['chunk_id']
        if id_ not in seen:
            seen.add(id_)
            result.append(doc)
        if len(result) >= k:
            break
    return result


class LexicalRetriever(BaseRetriever):
    bm25: Any

    def _get_relevant_documents(self, query, *, run_manager):
        tokens = lexical_tokens(query)
        if not tokens:
            return []
        # BM25 puro devuelve k documentos aunque ninguno comparta un término.
        return [d for d in self.bm25.invoke(query)
                if set(tokens).intersection(lexical_tokens(d.page_content))]


class SemanticRetriever(BaseRetriever):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    index: Any
    embeddings: Any
    namespace: str
    version: str
    expected: dict[str, Document]
    candidates: int = 20

    def _get_relevant_documents(self, query, *, run_manager):
        if not query.strip():
            return []
        vector = self.embeddings.embed_query(query)
        validate_vector(vector)
        response = retry(lambda: self.index.query(vector=vector, top_k=self.candidates,
            namespace=self.namespace, filter={'corpus_version': {'$eq': self.version}},
            include_metadata=True, include_values=False))
        result = []
        for match in response.matches:
            metadata = dict(match.metadata or {})
            id_ = metadata.get('chunk_id')
            if id_ not in self.expected or metadata != self.expected[id_].metadata:
                raise ValueError('Pinecone devolvió un chunk ajeno o alterado; repetí la ingesta.')
            result.append(Document(page_content=metadata['text'], metadata=metadata))
        return unique(result, self.candidates)


def make_retrievers(documents, semantic, candidates=20):
    if not documents:
        raise ValueError('No se puede construir BM25 sin corpus.')
    bm25 = BM25Retriever.from_documents(documents, preprocess_func=lexical_tokens, k=candidates)
    lexical = LexicalRetriever(bm25=bm25)
    ensemble = EnsembleRetriever(retrievers=[semantic, lexical], weights=[0.5, 0.5],
                                 c=60, id_key='chunk_id')
    return lexical, ensemble
