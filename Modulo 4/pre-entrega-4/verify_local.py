"""Verificación REAL de E5 y chunking, sin Pinecone ni Ollama."""
from collections import Counter
import json
from config import load_settings
from corpus import atomic_json, corpus_documents, load_corpus
from embeddings import LocalEmbeddings, validate_vector
from ingest import batches


def main():
    settings = load_settings()
    embeddings = LocalEmbeddings(settings)
    corpus = load_corpus(settings, embeddings)
    docs = corpus_documents(corpus)
    count = 0
    for group in batches(docs, settings.batch_size):
        vectors = embeddings.embed_documents([d.page_content for d in group])
        if len(vectors) != len(group):
            raise ValueError('Número incorrecto de embeddings.')
        for doc, vector in zip(group, vectors, strict=True):
            validate_vector(vector, 384)
            embeddings.check_capacity(doc.page_content)
            count += 1
    validate_vector(embeddings.embed_query('¿Cómo evitar bloquear el event loop?'), 384)
    report = {'kind': 'real-local-model-no-pinecone', 'embedding': embeddings.identity,
        'documents': len(corpus['contract']['files']), 'chunks': len(docs),
        'chunks_by_source': dict(Counter(d.metadata['source'] for d in docs)),
        'minimum_chunk_tokens': min(d.metadata['tokens'] for d in docs),
        'maximum_chunk_tokens': max(d.metadata['tokens'] for d in docs),
        'validated_document_embeddings': count, 'validated_query_embeddings': 1,
        'corpus_version': corpus['version']}
    atomic_json(settings.artifact_dir / 'local_verification.json', report)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    from cli import run
    run(main)
