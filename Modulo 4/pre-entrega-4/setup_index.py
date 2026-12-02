"""SDK nativo: índice dense Serverless; jamás elimina índices."""
import json
import time
from config import load_settings, setup_logging


def connect(settings):
    from pinecone import Pinecone
    return Pinecone(api_key=settings.require_key(), timeout=30)


def ensure_index(settings, client=None, timeout=180, poll=2, create=True):
    from pinecone import ServerlessSpec
    client = client if client is not None else connect(settings)
    if settings.index_name not in client.list_indexes().names():
        if not create:
            raise ValueError('No existe el índice. Ejecutá setup_index.py.')
        client.create_index(name=settings.index_name, dimension=settings.embedding_dimension,
            metric='cosine', spec=ServerlessSpec(cloud=settings.pinecone_cloud, region=settings.pinecone_region))
    deadline = time.monotonic() + timeout
    while True:
        info = client.describe_index(settings.index_name)
        if info.dimension != settings.embedding_dimension or info.metric != 'cosine':
            raise ValueError('Índice incompatible: se requieren dimensión 384 y métrica cosine. No se modificó.')
        spec = info.spec.to_dict() if hasattr(info.spec, 'to_dict') else info.spec
        serverless = spec.get('serverless', {})
        if serverless.get('cloud') != settings.pinecone_cloud or serverless.get('region') != settings.pinecone_region:
            raise ValueError('Índice incompatible: debe ser Serverless AWS us-east-1.')
        if info.status['ready']:
            return client.Index(host=info.host)
        if time.monotonic() >= deadline:
            raise TimeoutError('El índice no estuvo listo dentro del timeout.')
        time.sleep(poll)


def main():
    index = ensure_index(load_settings())
    stats = index.describe_index_stats()
    print(json.dumps(stats.to_dict(), indent=2, default=str))


if __name__ == '__main__':
    from cli import run
    run(main)
