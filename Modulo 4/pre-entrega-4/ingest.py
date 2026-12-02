"""Ingesta idempotente; publicación del corpus solo tras verificar visibilidad."""
import argparse
import logging
import random
import time
from config import load_settings
from corpus import atomic_json, build_corpus, corpus_documents, load_corpus
from embeddings import LocalEmbeddings, validate_vector
from setup_index import ensure_index

logger = logging.getLogger(__name__)


def batches(items, size):
    if size < 1:
        raise ValueError('Tamaño de lote inválido.')
    for start in range(0, len(items), size):
        yield items[start:start + size]


def retry(operation, attempts=4, sleep=time.sleep):
    for attempt in range(attempts):
        try:
            return operation()
        except Exception as exc:
            status = getattr(exc, 'status', None) or getattr(exc, 'status_code', None)
            transient = isinstance(exc, (TimeoutError, ConnectionError)) or status in {408, 429, 500, 502, 503, 504}
            # urllib3 transport errors, sin reintentar errores de autenticación o datos.
            transient |= type(exc).__name__ in {'ReadTimeoutError', 'ConnectTimeoutError', 'ProtocolError', 'MaxRetryError'}
            if not transient or attempt == attempts - 1:
                raise
            delay = min(16, 2 ** attempt) + random.uniform(0, 0.25)
            logger.warning('Error transitorio %s; reintento %d/%d.', type(exc).__name__, attempt + 1, attempts - 1)
            sleep(delay)


def remote_id(version, chunk_id):
    return f'{version}:{chunk_id}'


def verify_remote(index, settings, corpus, timeout=120, poll=2):
    """Fetch de todos los IDs esperados: detecta ingesta parcial y eventual consistency."""
    docs = corpus_documents(corpus)
    deadline = time.monotonic() + timeout
    while True:
        valid = True
        for group in batches(docs, settings.batch_size):
            expected = {remote_id(corpus['version'], d.metadata['chunk_id']): d for d in group}
            response = retry(lambda: index.fetch(ids=list(expected), namespace=settings.pinecone_namespace))
            vectors = response.vectors
            for id_, doc in expected.items():
                item = vectors.get(id_)
                if item is None or dict(item.metadata) != doc.metadata:
                    valid = False
                    break
                validate_vector(item.values, settings.embedding_dimension)
        if valid:
            return
        if time.monotonic() >= deadline:
            raise TimeoutError('Los chunks todavía no son visibles o su metadata no coincide. Reintentá la ingesta.')
        time.sleep(poll)


def ingest(settings, embeddings=None, index=None, prepare_only=False):
    if not prepare_only:
        settings.require_key()
    embeddings = embeddings if embeddings is not None else LocalEmbeddings(settings)
    corpus = build_corpus(settings, embeddings)
    docs = corpus_documents(corpus)
    if not prepare_only:
        index = index if index is not None else ensure_index(settings)
        for number, group in enumerate(batches(docs, settings.batch_size), 1):
            vectors = embeddings.embed_documents([d.page_content for d in group])
            if len(vectors) != len(group):
                raise ValueError('El encoder devolvió una cantidad incorrecta de embeddings.')
            records = []
            for doc, vector in zip(group, vectors, strict=True):
                validate_vector(vector, settings.embedding_dimension)
                records.append({'id': remote_id(corpus['version'], doc.metadata['chunk_id']),
                                'values': vector, 'metadata': doc.metadata})
            # Control conservador del límite HTTP de 2 MB, además del máximo de 100 registros.
            import json
            if len(json.dumps(records).encode('utf-8')) > 1_900_000:
                raise ValueError('Lote demasiado grande: reducí BATCH_SIZE.')
            retry(lambda: index.upsert(vectors=records, namespace=settings.pinecone_namespace))
            logger.info('Lote %d: %d chunks.', number, len(group))
        verify_remote(index, settings, corpus)
        atomic_json(settings.artifact_dir / 'remote.json', {'version': corpus['version'],
                    'index': settings.index_name, 'namespace': settings.pinecone_namespace})
    atomic_json(settings.artifact_dir / 'corpus.json', corpus)
    logger.info('%d documentos, %d chunks; versión %s; modo %s.',
                len(corpus['contract']['files']), len(docs), corpus['version'][:12],
                'preparación local' if prepare_only else 'Pinecone verificado')
    return corpus


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare-only', action='store_true', help='Chunking real sin llamar a Pinecone.')
    args = parser.parse_args()
    ingest(load_settings(), prepare_only=args.prepare_only)


if __name__ == '__main__':
    from cli import run
    run(main)
