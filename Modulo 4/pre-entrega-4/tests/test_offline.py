"""Mecánica offline con fixtures artificiales; no valida semántica de E5 ni Pinecone."""
import json
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from pydantic import ValidationError
from config import Settings
from corpus import atomic_json, build_corpus, corpus_documents, load_corpus
from embeddings import LocalEmbeddings, validate_vector
from evaluate import metrics
from ingest import batches, ingest, retry, verify_remote
from retriever import SemanticRetriever, make_retrievers, unique
from setup_index import ensure_index


class FakeEmbeddings:
    identity = {'model': 'test-only', 'dimension': 384}
    token_count = staticmethod(lambda text: len(text.split()))
    check_capacity = staticmethod(lambda text: None)
    embed_documents = staticmethod(lambda texts: [[1.0] + [0.0] * 383 for _ in texts])


@pytest.fixture
def settings(tmp_path):
    data = tmp_path / 'data'
    data.mkdir()
    (data / 'demo.md').write_text('# Sección\n\n' + 'palabra ' * 1100, encoding='utf-8')
    return Settings(data_dir=data, artifact_dir=tmp_path / 'artifacts', pinecone_api_key='test-not-a-real-key')


@pytest.mark.parametrize('values', [dict(chunk_overlap=450), dict(embedding_dimension=768),
    dict(batch_size=0), dict(batch_size=101), dict(top_k=4), dict(pinecone_region='eu-west-1'),
    dict(ollama_base_url='https://example.com'), dict(ollama_model='qwen:cloud'), dict(chunk_size=500)])
def test_invalid_config(values):
    with pytest.raises(ValidationError):
        Settings(**values)


def test_key_required_and_redacted():
    with pytest.raises(ValueError, match='manualmente'):
        Settings().require_key()
    assert 'sensitive-key' not in repr(Settings(pinecone_api_key='sensitive-key'))


@pytest.mark.parametrize('vector', [[0.0] * 384, [1.0] * 383, [float('nan')] * 384, [float('inf')] * 384])
def test_invalid_vector(vector):
    with pytest.raises(ValueError):
        validate_vector(vector)


def test_real_embedding_interface_with_mock():
    embedding = LocalEmbeddings.__new__(LocalEmbeddings)
    embedding.dimension = 384
    embedding.max_tokens = 512
    embedding.tokenizer = Mock()
    embedding.tokenizer.encode.side_effect = lambda text, **kw: list(range(len(text.split()) + 2))
    import numpy as np
    embedding.model = Mock()
    embedding.model.encode.return_value = np.array([[1.] + [0.] * 383])
    assert len(embedding.embed_query('consulta')) == 384
    assert embedding.model.encode.call_args.args[0] == ['query: consulta']
    embedding.embed_documents(['documento'])
    assert embedding.model.encode.call_args.args[0] == ['passage: documento']
    assert embedding.model.encode.call_args.kwargs['normalize_embeddings'] is True
    with pytest.raises(ValueError, match='no se truncará'):
        embedding.check_capacity('x ' * 512)


def test_chunking_metadata_ids_and_manifest(settings):
    a = build_corpus(settings, FakeEmbeddings())
    b = build_corpus(settings, FakeEmbeddings())
    assert a == b
    docs = corpus_documents(a)
    assert len(docs) >= 3
    assert len({d.metadata['chunk_id'] for d in docs}) == len(docs)
    for doc in docs:
        assert 0 < doc.metadata['tokens'] <= 450
        assert doc.metadata['text'] == doc.page_content
        assert doc.metadata['page'] == 1
        assert {'document_id', 'chunk_id', 'source', 'section', 'tags', 'category'} <= doc.metadata.keys()
    atomic_json(settings.artifact_dir / 'corpus.json', a)
    assert load_corpus(settings, FakeEmbeddings()) == a
    (settings.data_dir / 'demo.md').write_text('modificado', encoding='utf-8')
    with pytest.raises(ValueError, match='Cambió data'):
        load_corpus(settings)
    assert build_corpus(settings, FakeEmbeddings())['version'] != a['version']


def test_namespace_manifest_rejected(settings):
    corpus = build_corpus(settings, FakeEmbeddings())
    atomic_json(settings.artifact_dir / 'corpus.json', corpus)
    with pytest.raises(ValueError, match='namespace'):
        load_corpus(settings.model_copy(update={'pinecone_namespace': 'otro'}))


def test_batches():
    assert list(batches(list(range(205)), 100)) == [list(range(100)), list(range(100, 200)), list(range(200, 205))]
    assert list(batches([], 100)) == []
    with pytest.raises(ValueError):
        list(batches([1], 0))


class HTTPError(Exception):
    def __init__(self, status):
        self.status = status


def test_retry_transient_and_permanent():
    op = Mock(side_effect=[HTTPError(429), HTTPError(503), 'ok'])
    sleep = Mock()
    assert retry(op, sleep=sleep) == 'ok'
    assert sleep.call_count == 2
    op = Mock(side_effect=HTTPError(401))
    with pytest.raises(HTTPError):
        retry(op, sleep=sleep)
    assert op.call_count == 1
    op = Mock(side_effect=TimeoutError())
    with pytest.raises(TimeoutError):
        retry(op, attempts=3, sleep=Mock())
    assert op.call_count == 3


def fake_index():
    records = {}
    index = Mock()
    def upsert(vectors, namespace):
        records.update({(namespace, r['id']): SimpleNamespace(metadata=r['metadata'], values=r['values']) for r in vectors})
    def fetch(ids, namespace):
        return SimpleNamespace(vectors={id_: records[(namespace, id_)] for id_ in ids if (namespace, id_) in records})
    index.upsert.side_effect = upsert
    index.fetch.side_effect = fetch
    return index, records


def test_ingest_idempotency_and_namespace(settings):
    index, records = fake_index()
    a = ingest(settings, embeddings=FakeEmbeddings(), index=index)
    count = len(records)
    ingest(settings, embeddings=FakeEmbeddings(), index=index)
    assert len(records) == count == len(a['documents'])
    assert all(ns == settings.pinecone_namespace for ns, id_ in records)
    assert load_corpus(settings)['version'] == a['version']


def test_partial_ingest_not_published(settings):
    index, _ = fake_index()
    index.upsert.side_effect = HTTPError(400)
    with pytest.raises(HTTPError):
        ingest(settings, embeddings=FakeEmbeddings(), index=index)
    assert not (settings.artifact_dir / 'corpus.json').exists()


def test_missing_remote_timeout(settings):
    corpus = build_corpus(settings, FakeEmbeddings())
    index, _ = fake_index()
    with pytest.raises(TimeoutError):
        verify_remote(index, settings, corpus, timeout=0)


def index_client(dimension=384, metric='cosine', ready=True):
    client = Mock()
    client.list_indexes.return_value.names.return_value = ['curso-rag-modulo4']
    client.describe_index.return_value = SimpleNamespace(dimension=dimension, metric=metric,
        spec={'serverless': {'cloud': 'aws', 'region': 'us-east-1'}}, status={'ready': ready}, host='test')
    return client


@pytest.mark.parametrize('dimension,metric', [(768, 'cosine'), (384, 'dotproduct')])
def test_incompatible_index_not_recreated(settings, dimension, metric):
    client = index_client(dimension, metric)
    with pytest.raises(ValueError):
        ensure_index(settings, client=client)
    client.create_index.assert_not_called()
    client.delete_index.assert_not_called()


def test_index_timeout_and_creation(settings):
    client = index_client(ready=False)
    with pytest.raises(TimeoutError):
        ensure_index(settings, client=client, timeout=0)
    client = index_client()
    client.list_indexes.return_value.names.return_value = []
    ensure_index(settings, client=client)
    assert client.create_index.call_args.kwargs['dimension'] == 384
    client.delete_index.assert_not_called()


class FixedRetriever(BaseRetriever):
    docs: list[Document]
    def _get_relevant_documents(self, query, *, run_manager):
        return self.docs


def test_ensemble_rrf_deduplication():
    docs = [Document(page_content=f'asyncio.to_thread lectura disco {i}', metadata={'chunk_id': str(i)}) for i in range(8)]
    semantic = FixedRetriever(docs=[docs[1], docs[0], docs[2]])
    lexical, ensemble = make_retrievers(docs, semantic)
    result = unique(ensemble.invoke('asyncio.to_thread'), 5)
    assert len(result) == 5
    assert len({d.metadata['chunk_id'] for d in result}) == 5
    assert ensemble.weights == [0.5, 0.5]
    assert ensemble.c == 60 and ensemble.id_key == 'chunk_id'
    assert lexical.invoke('zzzzunknown') == []
    assert lexical.invoke('') == []
    # Verificación independiente de la fórmula RRF y orden.
    lists = [semantic.invoke('asyncio.to_thread'), lexical.invoke('asyncio.to_thread')]
    scores = {}
    for ranking in lists:
        for rank, doc in enumerate(ranking, 1):
            id_ = doc.metadata['chunk_id']
            scores[id_] = scores.get(id_, 0) + 0.5 / (60 + rank)
    assert [d.metadata['chunk_id'] for d in result] == sorted(scores, key=scores.get, reverse=True)[:5]


def test_semantic_namespace_filter_and_tampering():
    metadata = {'chunk_id': 'a', 'text': 'texto', 'corpus_version': 'v'}
    doc = Document(page_content='texto', metadata=metadata)
    index = Mock()
    index.query.return_value = SimpleNamespace(matches=[SimpleNamespace(metadata=metadata)])
    embed = Mock()
    embed.embed_query.return_value = [1.] + [0.] * 383
    retriever = SemanticRetriever(index=index, embeddings=embed, namespace='aislado', version='v', expected={'a': doc})
    assert retriever.invoke('pregunta')[0].page_content == 'texto'
    assert index.query.call_args.kwargs['namespace'] == 'aislado'
    assert index.query.call_args.kwargs['filter'] == {'corpus_version': {'$eq': 'v'}}
    index.query.return_value = SimpleNamespace(matches=[])
    assert retriever.invoke('pregunta') == []
    assert retriever.invoke('') == []
    index.query.return_value = SimpleNamespace(matches=[SimpleNamespace(metadata={'chunk_id': 'ajeno'})])
    with pytest.raises(ValueError):
        retriever.invoke('pregunta')


@pytest.mark.parametrize('retrieved,relevant,p,r', [([], ['a'], 0, 0),
    (['a'], ['a', 'b'], .2, .5), (['a', 'a'], ['a'], .2, 1),
    (['a','b','c','d','e'], ['a','c'], .4, 1),
    (['1','2','3','4','5','6'], ['6'], 0, 0)])
def test_metrics_empty_partial_unique_and_top5(retrieved, relevant, p, r):
    assert metrics(retrieved, relevant) == {'precision_at_5': p, 'recall_at_5': r}


def test_golden_no_relevant_rejected():
    with pytest.raises(ValueError):
        metrics([], [])


def test_cli_redacts_secret_values(monkeypatch):
    from cli import safe_message
    monkeypatch.setenv('PINECONE_API_KEY', 'fixture-secret-never-real')
    assert safe_message('error fixture-secret-never-real') == 'error [REDACTED]'


def test_rag_public_modes_and_empty_results(settings):
    from rag import RAGSystem
    embeddings = FakeEmbeddings()
    embeddings.embed_query = lambda text: [1.] + [0.] * 383
    index, _ = fake_index()
    corpus = ingest(settings, embeddings=embeddings, index=index)
    docs = corpus_documents(corpus)
    index.query.return_value = SimpleNamespace(matches=[SimpleNamespace(metadata=docs[0].metadata)])
    rag = RAGSystem(settings, embeddings=embeddings, index=index)
    assert len(rag.semantic_search('palabra')) == 1
    assert len(rag.hybrid_search('palabra')) <= 5
    assert rag.hybrid_search('') == []
    index.query.return_value = SimpleNamespace(matches=[])
    assert rag.semantic_search('zzzz') == []
    assert rag.bm25_search('zzzz') == []
    assert rag.hybrid_search('zzzz') == []
    lexical = RAGSystem(settings, lexical_only=True)
    with pytest.raises(ValueError, match='requiere Pinecone'):
        lexical.hybrid_search('palabra')


@pytest.mark.parametrize('parsed,reason,error', [
    ({'answer': 'Respuesta', 'citations': ['id1'], 'information_found': True}, 'stop', None),
    ({'answer': 'Respuesta', 'citations': ['ajeno'], 'information_found': True}, 'stop', 'ajenas'),
    ({'answer': 'Respuesta', 'citations': [], 'information_found': True}, 'stop', 'citas'),
    ({'answer': 'No sé', 'citations': [], 'information_found': False}, 'stop', None),
    ({'answer': 'Respuesta', 'citations': ['id1'], 'information_found': True}, 'length', 'truncada')])
def test_optional_generator_citation_controls(settings, monkeypatch, parsed, reason, error):
    import sys
    from rag import RAGSystem
    tokenizer = Mock()
    tokenizer.apply_chat_template.return_value = [1] * 100
    monkeypatch.setitem(sys.modules, 'transformers', SimpleNamespace(
        AutoTokenizer=SimpleNamespace(from_pretrained=lambda *a, **kw: tokenizer)))
    llm = Mock()
    llm.with_structured_output.return_value.invoke.return_value = {
        'raw': SimpleNamespace(response_metadata={'done_reason': reason}),
        'parsed': parsed, 'parsing_error': None}
    monkeypatch.setitem(sys.modules, 'langchain_ollama', SimpleNamespace(ChatOllama=lambda **kw: llm))
    rag = RAGSystem.__new__(RAGSystem)
    rag.settings = settings
    rag.hybrid_search = lambda q: [Document(page_content='evidencia', metadata={'chunk_id': 'id1', 'source': 'demo.md'})]
    if error:
        with pytest.raises(ValueError, match=error):
            rag.generate('Pregunta')
    else:
        result = rag.generate('Pregunta')
        assert result['sources'] == ([{'chunk_id': 'id1', 'source': 'demo.md'}] if parsed['information_found'] else [])
    assert llm.with_structured_output.call_args.kwargs['method'] == 'json_schema'
