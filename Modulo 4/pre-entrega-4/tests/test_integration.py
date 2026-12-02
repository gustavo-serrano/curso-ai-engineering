"""Prueba REAL opt-in: requiere ingesta existente, no elimina ni modifica el índice."""
import os
import pytest


@pytest.mark.integration
@pytest.mark.skipif(os.environ.get('RUN_PINECONE_TESTS') != '1', reason='Pinecone real requiere RUN_PINECONE_TESTS=1 y clave.')
def test_real_pinecone_retrieval():
    from rag import RAGSystem
    from embeddings import validate_vector
    rag = RAGSystem()
    vector = rag.embeddings.embed_query('¿Qué es recuperación PITR?')
    validate_vector(vector, 384)
    for search in (rag.semantic_search, rag.bm25_search, rag.hybrid_search):
        docs = search('¿Cómo usar pg_dump y pg_restore para respaldar PostgreSQL?')
        assert 0 < len(docs) <= 5
        assert len({d.metadata['chunk_id'] for d in docs}) == len(docs)
        assert all(d.metadata['corpus_version'] == rag.corpus['version'] for d in docs)
