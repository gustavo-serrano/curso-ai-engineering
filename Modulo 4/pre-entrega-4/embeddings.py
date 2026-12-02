"""E5 real, CPU, prefijos asimétricos y rechazo explícito de truncamiento."""
import math
from langchain_core.embeddings import Embeddings
from config import BASE_DIR


def validate_vector(vector, dimension=384):
    if len(vector) != dimension or any(not math.isfinite(float(v)) for v in vector):
        raise ValueError('Embedding con dimensión incorrecta o valores no finitos.')
    norm = math.sqrt(sum(float(v) ** 2 for v in vector))
    if not math.isclose(norm, 1.0, abs_tol=1e-4):
        raise ValueError('El embedding debe estar normalizado.')


class LocalEmbeddings(Embeddings):
    def __init__(self, settings):
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer(settings.embedding_model, device='cpu',
            cache_folder=str(BASE_DIR / '.cache' / 'huggingface'), trust_remote_code=False)
        self.tokenizer = self.model.tokenizer
        self.dimension = self.model.get_embedding_dimension()
        if self.dimension != settings.embedding_dimension:
            raise ValueError('La dimensión real del modelo no coincide con la configuración.')
        self.max_tokens = min(512, self.model.max_seq_length, self.tokenizer.model_max_length)
        from huggingface_hub import try_to_load_from_cache
        from pathlib import Path
        cached = try_to_load_from_cache(settings.embedding_model, 'config.json',
                                      cache_dir=str(BASE_DIR / '.cache' / 'huggingface'))
        revision = Path(cached).parent.name if isinstance(cached, str) else None
        if not revision:
            raise ValueError('No se pudo identificar la revisión local del modelo.')
        self.identity = {'model': settings.embedding_model, 'revision': revision,
                         'dimension': self.dimension, 'normalized': True,
                         'max_tokens': self.max_tokens, 'prefixes': ['passage: ', 'query: ']}

    def token_count(self, text):
        return len(self.tokenizer.encode(text, add_special_tokens=False, truncation=False, verbose=False))

    def check_capacity(self, text, query=False):
        prefix = 'query: ' if query else 'passage: '
        n = len(self.tokenizer.encode(prefix + text, add_special_tokens=True, truncation=False, verbose=False))
        if n > self.max_tokens:
            raise ValueError(f'Entrada de {n} tokens excede {self.max_tokens}; no se truncará.')

    def _encode(self, texts, query=False):
        for text in texts:
            self.check_capacity(text, query=query)
        vectors = self.model.encode([('query: ' if query else 'passage: ') + t for t in texts],
            batch_size=8, normalize_embeddings=True, show_progress_bar=False).tolist()
        for vector in vectors:
            validate_vector(vector, self.dimension)
        return vectors

    def embed_documents(self, texts):
        return self._encode(texts)

    def embed_query(self, text):
        return self._encode([text], query=True)[0]
