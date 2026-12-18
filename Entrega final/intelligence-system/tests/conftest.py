"""Los tests unitarios usan un encoder mínimo; la demo real usa E5, no este doble."""

import math
import re

import pytest

import app.rag


class TinyEmbedder:
    def __init__(self, settings=None):
        pass

    def tokens(self, text):
        return len(text.split())

    def encode(self, texts, *, query=False):
        vectors = []
        for text in texts:
            tokens = re.findall(r"\w+", text.lower())
            v = [0.1] * 12
            for word in tokens:
                v[sum(word.encode()) % 12] += 1
            norm = math.sqrt(sum(x * x for x in v))
            vectors.append([x / norm for x in v])
        return vectors


@pytest.fixture(autouse=True)
def local_encoder(monkeypatch):
    monkeypatch.setattr(app.rag, "E5Embedder", TinyEmbedder)
