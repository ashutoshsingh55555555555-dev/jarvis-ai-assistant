"""Embedding provider abstractions and local embedding generators for JARVIS."""

from __future__ import annotations
import math
import hashlib
from abc import ABC, abstractmethod
from typing import List, Optional
from config.settings import get_settings


class BaseEmbeddingProvider(ABC):
    """Abstract interface for text embedding models."""

    @property
    @abstractmethod
    def dimension(self) -> int:
        pass

    @abstractmethod
    def embed_text(self, text: str) -> List[float]:
        pass

    @abstractmethod
    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        pass


class HashEmbeddingProvider(BaseEmbeddingProvider):
    """
    Deterministic, lightweight, zero-dependency embedding provider.
    Uses MD5/SHA256 bag-of-words projection to generate fixed-dimension dense vectors.
    Guarantees local vector similarity search works out of the box without downloading external models.
    """

    def __init__(self, dimension: int = 128):
        self._dim = dimension

    @property
    def dimension(self) -> int:
        return self._dim

    def embed_text(self, text: str) -> List[float]:
        if not text:
            return [0.0] * self._dim

        vec = [0.0] * self._dim
        words = text.lower().split()
        if not words:
            return vec

        for word in words:
            # Map word hash into dimension buckets
            h = int(hashlib.md5(word.encode("utf-8")).hexdigest(), 16)
            idx = h % self._dim
            sign = 1.0 if (h >> 8) % 2 == 0 else -1.0
            vec[idx] += sign

        # L2 Normalize
        norm = math.sqrt(sum(x * x for x in vec))
        if norm > 0:
            vec = [x / norm for x in vec]
        return vec

    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        return [self.embed_text(t) for t in texts]


class SentenceTransformerEmbedding(BaseEmbeddingProvider):
    """Local SentenceTransformer embedding provider (lazy loaded)."""

    def __init__(self, model_name: Optional[str] = None):
        self.settings = get_settings()
        self.model_name = model_name or self.settings.embedding_model
        self._model = None

    def _load_model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer(self.model_name)

    @property
    def dimension(self) -> int:
        return 384

    def embed_text(self, text: str) -> List[float]:
        self._load_model()
        vec = self._model.encode(text, convert_to_numpy=True)
        return vec.tolist()

    def embed_batch(self, texts: List[str]) -> List[List[float]]:
        self._load_model()
        vecs = self._model.encode(texts, convert_to_numpy=True)
        return vecs.tolist()
