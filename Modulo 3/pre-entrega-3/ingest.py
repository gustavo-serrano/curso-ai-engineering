"""Ingesta reproducible: tokenizer real, Sentence Transformers y Chroma local."""

import argparse
import hashlib
import json
import logging
import time
from collections import defaultdict
from pathlib import Path

from config import BASE_DIR, Settings, load_settings, setup_logging
import chromadb
from chromadb.config import Settings as ChromaSettings
from chromadb.errors import NotFoundError
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

logger = logging.getLogger(__name__)
OWNER = "coderhouse_pre_entrega_3"


class IndexErrorLocal(Exception):
    """Índice ausente, ajeno o incompatible; no equivale a falta de información."""


class LocalEmbeddings(Embeddings):
    """Embeddings REALES. Prefijos E5 y verificación previa al encode sin truncar.

    La interfaz Embeddings aporta aembed_query/aembed_documents ejecutando el
    trabajo de CPU en un executor, sin bloquear el event loop de LangChain.
    """

    def __init__(self, model_name: str):
        from sentence_transformers import SentenceTransformer
        from huggingface_hub import try_to_load_from_cache

        logger.info("Cargando embeddings locales: %s (CPU)", model_name)
        self.model_name = model_name
        self.model = SentenceTransformer(
            model_name, device="cpu", cache_folder=str(BASE_DIR / ".cache" / "huggingface"),
            trust_remote_code=False,
        )
        self.tokenizer = self.model.tokenizer
        self.max_tokens = min(self.model.max_seq_length, self.tokenizer.model_max_length)
        self.document_prefix = "passage: " if "multilingual-e5" in model_name else ""
        self.query_prefix = "query: " if "multilingual-e5" in model_name else ""
        # Transformers 5 no siempre conserva _commit_hash en la configuración.
        # Recuperar la revisión del snapshot local, sin una consulta adicional.
        cached = try_to_load_from_cache(model_name, "config.json", cache_dir=str(BASE_DIR / ".cache" / "huggingface"))
        revision = Path(cached).parent.name if isinstance(cached, str) else None
        self.identity = {
            "model": model_name, "revision": revision, "normalize": True,
            "document_prefix": self.document_prefix, "query_prefix": self.query_prefix,
            "max_tokens": self.max_tokens, "dimension": self.model.get_embedding_dimension(),
        }

    def token_count(self, text: str) -> int:
        return len(self.tokenizer.encode(text, add_special_tokens=False, truncation=False, verbose=False))

    def check_capacity(self, text: str, *, query=False):
        prefix = self.query_prefix if query else self.document_prefix
        cantidad = len(self.tokenizer.encode(prefix + text, add_special_tokens=True, truncation=False, verbose=False))
        if cantidad > self.max_tokens:
            raise ValueError("El texto supera la capacidad efectiva de embeddings; no se truncará.")

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        for text in texts:
            self.check_capacity(text)
        return self.model.encode(
            [self.document_prefix + text for text in texts], batch_size=4,
            normalize_embeddings=True, show_progress_bar=False,
        ).tolist()

    def embed_query(self, text: str) -> list[float]:
        self.check_capacity(text, query=True)
        return self.model.encode(
            self.query_prefix + text, normalize_embeddings=True, show_progress_bar=False,
        ).tolist()


def load_documents(data_dir) -> list[Document]:
    archivos = sorted(p for p in data_dir.rglob("*") if p.is_file() and p.suffix.lower() in {".txt", ".md"})
    documentos = []
    for archivo in archivos:
        contenido = archivo.read_text(encoding="utf-8").strip()
        if not contenido:
            raise ValueError("Se encontró un documento vacío.")
        documentos.append(Document(page_content=contenido, metadata={
            "source": archivo.relative_to(data_dir).as_posix(),
        }))
    if not documentos:
        raise ValueError("No hay documentos .txt o .md en data/.")
    return documentos


def split_documents(documentos: list[Document], settings: Settings, embeddings) -> list[Document]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.chunk_size, chunk_overlap=settings.chunk_overlap,
        length_function=embeddings.token_count,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    chunks = splitter.split_documents(documentos)
    contadores = defaultdict(int)
    for chunk in chunks:
        origen = chunk.metadata["source"]
        contadores[origen] += 1
        tokens = embeddings.token_count(chunk.page_content)
        if tokens > settings.chunk_size:
            raise ValueError("Un chunk supera CHUNK_SIZE; revisar tokenizador y separadores.")
        embeddings.check_capacity(chunk.page_content)
        chunk.metadata.update(chunk_number=contadores[origen],
                              chunk_id=f"{origen}#chunk-{contadores[origen]}", tokens=tokens)
    return chunks


def make_manifest(settings: Settings, embeddings, documentos: list[Document]) -> dict:
    return {
        "version": 1, "owner": OWNER, "embedding": embeddings.identity,
        "chunking": {"size": settings.chunk_size, "overlap": settings.chunk_overlap,
                     "splitter": "RecursiveCharacterTextSplitter", "length": "embedding_tokenizer"},
        "metric": "cosine",
        "files": {doc.metadata["source"]: hashlib.sha256(doc.page_content.encode("utf-8")).hexdigest()
                  for doc in documentos},
    }


def client_for(settings: Settings):
    return chromadb.PersistentClient(
        path=str(settings.persist_dir), settings=ChromaSettings(anonymized_telemetry=False)
    )


def manifest_path(settings: Settings):
    return settings.persist_dir / f"{settings.collection_name}.manifest.json"


def find_collection(client, name):
    try:
        return client.get_collection(name, embedding_function=None)
    except NotFoundError:
        return None


def verify_index(settings: Settings, embeddings, client, expected: dict):
    collection = find_collection(client, settings.collection_name)
    if collection is None:
        raise IndexErrorLocal("No existe la colección. Ejecutá ingest.py.")
    if (collection.metadata or {}).get("owner") != OWNER:
        raise IndexErrorLocal("La colección no pertenece a esta pre-entrega; no se modificará.")
    ruta = manifest_path(settings)
    if not ruta.exists():
        raise IndexErrorLocal("Falta el manifiesto. Ejecutá ingest.py --rebuild.")
    try:
        guardado = json.loads(ruta.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        raise IndexErrorLocal("Manifiesto ilegible. Ejecutá ingest.py --rebuild.") from None
    if any(guardado.get(clave) != valor for clave, valor in expected.items()):
        raise IndexErrorLocal("Cambió el modelo, chunking o dataset. Ejecutá ingest.py --rebuild.")
    fingerprint = hashlib.sha256(json.dumps(expected, sort_keys=True).encode()).hexdigest()
    if (collection.metadata or {}).get("fingerprint") != fingerprint:
        raise IndexErrorLocal("El manifiesto y la colección no coinciden. Usá --rebuild.")
    ids = collection.get(include=[])["ids"]
    if collection.count() != guardado.get("chunk_count") or set(ids) != set(guardado.get("ids", [])):
        raise IndexErrorLocal("El contenido de la colección es inconsistente. Usá --rebuild.")
    if collection.configuration["hnsw"]["space"] != "cosine":
        raise IndexErrorLocal("La métrica de la colección no es coseno.")
    return guardado


def open_vectorstore(settings: Settings, embeddings=None):
    embeddings = embeddings if embeddings is not None else LocalEmbeddings(settings.embedding_model)
    documentos = load_documents(settings.data_dir)
    client = client_for(settings)
    verify_index(settings, embeddings, client, make_manifest(settings, embeddings, documentos))
    return Chroma(client=client, collection_name=settings.collection_name,
                  embedding_function=embeddings, create_collection_if_not_exists=False)


def ingest(settings: Settings, *, rebuild=False, embeddings=None) -> dict:
    inicio = time.perf_counter()
    logger.info("Inicio de la ingesta")
    documentos = load_documents(settings.data_dir)
    embeddings = embeddings if embeddings is not None else LocalEmbeddings(settings.embedding_model)
    expected = make_manifest(settings, embeddings, documentos)
    client = client_for(settings)
    existente = find_collection(client, settings.collection_name)
    if existente is not None:
        if (existente.metadata or {}).get("owner") != OWNER:
            raise IndexErrorLocal("Colección ajena: no se puede reemplazar, incluso con --rebuild.")
        if not rebuild:
            guardado = verify_index(settings, embeddings, client, expected)
            logger.info("Colección reutilizada: %d chunks, sin duplicados", guardado["chunk_count"])
            return guardado
    chunks = split_documents(documentos, settings, embeddings)
    if existente is not None:
        # Borrar únicamente la colección identificada y verificada, nunca directorios.
        client.delete_collection(settings.collection_name)
    fingerprint = hashlib.sha256(json.dumps(expected, sort_keys=True).encode()).hexdigest()
    client.create_collection(
        settings.collection_name, embedding_function=None,
        configuration={"hnsw": {"space": "cosine"}},
        metadata={"owner": OWNER, "fingerprint": fingerprint},
    )
    vectorstore = Chroma(client=client, collection_name=settings.collection_name,
                         embedding_function=embeddings, create_collection_if_not_exists=False)
    ids = [chunk.metadata["chunk_id"] for chunk in chunks]
    vectorstore.add_documents(chunks, ids=ids)
    resultado = expected | {
        "document_count": len(documentos), "chunk_count": len(chunks), "ids": ids,
        "document_tokens": {doc.metadata["source"]: embeddings.token_count(doc.page_content) for doc in documentos},
        "chunk_tokens": [chunk.metadata["tokens"] for chunk in chunks],
    }
    ruta = manifest_path(settings)
    temporal = ruta.with_suffix(".tmp")
    temporal.write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
    temporal.replace(ruta)
    logger.info("Colección creada: %d documentos, %d chunks, %d tokens de origen, %.2f segundos",
                len(documentos), len(chunks), sum(resultado["document_tokens"].values()), time.perf_counter() - inicio)
    return resultado


if __name__ == "__main__":
    argumentos = argparse.ArgumentParser(description="Indexar documentos locales con embeddings reales.")
    argumentos.add_argument("--rebuild", action="store_true", help="Recrear solo la colección propia.")
    opciones = argumentos.parse_args()
    configuracion = load_settings()
    setup_logging(configuracion)
    try:
        resultado = ingest(configuracion, rebuild=opciones.rebuild)
        print(json.dumps({k: resultado[k] for k in ("document_count", "chunk_count", "document_tokens", "chunk_tokens")}, indent=2))
    except Exception as error:
        if isinstance(error, (IndexErrorLocal, ValueError)):
            print(f"Error de ingesta: {error}")
        else:
            print(f"Error técnico de ingesta: {type(error).__name__}")
        raise SystemExit(1) from None
