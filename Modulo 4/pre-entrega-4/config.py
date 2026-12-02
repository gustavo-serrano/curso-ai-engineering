"""Configuración propia del módulo; nunca carga secretos de otras entregas."""
import logging
import os
from pathlib import Path
from urllib.parse import urlparse

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

BASE_DIR = Path(__file__).resolve().parent
os.environ['HF_HOME'] = str(BASE_DIR / '.cache' / 'huggingface')
os.environ['HF_HUB_DISABLE_IMPLICIT_TOKEN'] = '1'
os.environ['HF_HUB_DISABLE_TELEMETRY'] = '1'
os.environ['LANGCHAIN_TRACING_V2'] = 'false'
os.environ['LANGSMITH_TRACING'] = 'false'


class Settings(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)
    pinecone_api_key: SecretStr = SecretStr('')
    index_name: str = Field(default='curso-rag-modulo4', pattern=r'^[a-z0-9][a-z0-9-]{0,43}[a-z0-9]$')
    pinecone_namespace: str = Field(default='documentacion-tecnica', min_length=1)
    pinecone_cloud: str = 'aws'
    pinecone_region: str = 'us-east-1'
    embedding_model: str = 'intfloat/multilingual-e5-small'
    embedding_dimension: int = 384
    chunk_size: int = Field(default=450, ge=1, le=450)
    chunk_overlap: int = Field(default=50, ge=0)
    batch_size: int = Field(default=100, ge=1, le=100)
    top_k: int = 5
    ollama_model: str = 'qwen2.5:3b'
    ollama_base_url: str = 'http://localhost:11434'
    data_dir: Path = BASE_DIR / 'data'
    artifact_dir: Path = BASE_DIR / 'artifacts'

    @model_validator(mode='after')
    def validate_contract(self):
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError('CHUNK_OVERLAP debe ser menor que CHUNK_SIZE.')
        if (self.embedding_model, self.embedding_dimension) != ('intfloat/multilingual-e5-small', 384):
            raise ValueError('Esta entrega exige multilingual-e5-small de 384 dimensiones.')
        if (self.pinecone_cloud, self.pinecone_region) != ('aws', 'us-east-1'):
            raise ValueError('Usar AWS us-east-1 para Starter.')
        if self.top_k != 5:
            raise ValueError('TOP_K debe ser 5 para esta evaluación.')
        u = urlparse(self.ollama_base_url)
        if (u.scheme != 'http' or u.hostname not in {'localhost', '127.0.0.1', '::1'}
                or u.username or u.password or u.query or u.fragment or u.path not in {'', '/'}):
            raise ValueError('Ollama debe ser un servidor HTTP local sin credenciales.')
        if self.ollama_model != 'qwen2.5:3b':
            raise ValueError('Usar el modelo local qwen2.5:3b.')
        return self

    def require_key(self):
        key = self.pinecone_api_key.get_secret_value().strip()
        if not key:
            raise ValueError('Configurá PINECONE_API_KEY manualmente en el .env de pre-entrega-4.')
        return key


def load_settings():
    values = {**dotenv_values(BASE_DIR / '.env', interpolate=False), **os.environ}
    names = set(Settings.model_fields) - {'data_dir', 'artifact_dir'}
    return Settings(**{k: values[k.upper()] for k in names if k.upper() in values})


def setup_logging():
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(name)s: %(message)s')
    for name in ('httpx', 'httpcore', 'pinecone', 'huggingface_hub'):
        logging.getLogger(name).setLevel(logging.WARNING)
