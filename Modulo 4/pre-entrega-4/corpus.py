"""Corpus determinista, manifiesto inmutable y escritura local atómica."""
import hashlib
import json
import os
import re
from pathlib import Path
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(',', ':')).encode('utf-8')).hexdigest()


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(temporary, path)


def build_corpus(settings, embeddings):
    splitter = RecursiveCharacterTextSplitter(chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap, length_function=embeddings.token_count,
        separators=['\n\n', '\n', '. ', ' ', ''])
    chunks, files = [], {}
    for path in sorted(settings.data_dir.rglob('*.md')):
        source = path.relative_to(settings.data_dir).as_posix()
        text = path.read_text(encoding='utf-8').strip()
        if not text:
            raise ValueError(f'Documento vacío: {source}')
        files[source] = hashlib.sha256(text.encode('utf-8')).hexdigest()
        document_id = source.removesuffix('.md')
        headings = [(m.start(), m.group(1)) for m in re.finditer(r'^#{1,6}\s+(.+)$', text, re.M)]
        docs = splitter.create_documents([text])
        previous_start = -1
        for number, doc in enumerate(docs, 1):
            # No usar el cálculo upstream de offset basado en overlap en caracteres:
            # aquí overlap está expresado en tokens, no caracteres.
            start = text.find(doc.page_content, previous_start + 1)
            if start < 0:
                raise ValueError('No se pudo localizar el chunk dentro del Markdown original.')
            previous_start = start
            doc.metadata['start_index'] = start
            section = next((h for pos, h in reversed(headings) if pos <= start), path.stem)
            embeddings.check_capacity(doc.page_content)
            tokens = embeddings.token_count(doc.page_content)
            if tokens > settings.chunk_size:
                raise ValueError('Chunk excede el presupuesto de tokens.')
            chunk_id = f'{document_id}:{number:03d}:{digest(doc.page_content)[:16]}'
            doc.metadata.update(document_id=document_id, chunk_id=chunk_id, source=source,
                page=1, category=path.stem, tags=[path.stem, 'documentacion-tecnica'],
                section=section, chunk_number=number, tokens=tokens, text=doc.page_content)
            chunks.append(doc)
    if not chunks:
        raise ValueError('No hay documentos Markdown en data/.')
    contract = {'schema': 1, 'files': files, 'embedding': embeddings.identity,
        'chunking': {'size': settings.chunk_size, 'overlap': settings.chunk_overlap,
                     'splitter': 'RecursiveCharacterTextSplitter'},
        'index': settings.index_name, 'namespace': settings.pinecone_namespace, 'metric': 'cosine',
        'chunks': [{'text': d.page_content, 'metadata': dict(d.metadata)} for d in chunks]}
    version = digest(contract)
    for d in chunks:
        d.metadata['corpus_version'] = version
    return {'version': version, 'contract': contract,
            'documents': [{'page_content': d.page_content, 'metadata': d.metadata} for d in chunks]}


def corpus_documents(corpus):
    return [Document(**d) for d in corpus['documents']]


def load_corpus(settings, embeddings=None):
    path = settings.artifact_dir / 'corpus.json'
    if not path.exists():
        raise ValueError('Falta artifacts/corpus.json. Ejecutá ingest.py --prepare-only.')
    corpus = json.loads(path.read_text(encoding='utf-8'))
    contract = corpus['contract']
    if digest(contract) != corpus['version']:
        raise ValueError('Manifiesto alterado.')
    if contract['namespace'] != settings.pinecone_namespace or contract['index'] != settings.index_name:
        raise ValueError('El corpus pertenece a otro índice o namespace.')
    if (contract['chunking']['size'], contract['chunking']['overlap']) != (settings.chunk_size, settings.chunk_overlap):
        raise ValueError('Cambió el chunking; prepará nuevamente el corpus.')
    actual = {p.relative_to(settings.data_dir).as_posix(): hashlib.sha256(p.read_text(encoding='utf-8').strip().encode('utf-8')).hexdigest()
              for p in sorted(settings.data_dir.rglob('*.md'))}
    if actual != contract['files']:
        raise ValueError('Cambió data/; ejecutá ingest.py antes de consultar.')
    if embeddings is not None and contract['embedding'] != embeddings.identity:
        raise ValueError('Modelo o revisión distintos de la ingesta.')
    expected = [{'page_content': d['text'], 'metadata': {**d['metadata'], 'corpus_version': corpus['version']}}
                for d in contract['chunks']]
    if corpus['documents'] != expected:
        raise ValueError('Los chunks no coinciden con el contrato.')
    return corpus
