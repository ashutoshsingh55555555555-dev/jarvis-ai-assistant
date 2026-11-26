"""Vector store abstraction and local cosine similarity index for JARVIS."""

from __future__ import annotations
import json
import math
from abc import ABC, abstractmethod
from pathlib import Path
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from memory.embeddings import BaseEmbeddingProvider, HashEmbeddingProvider
from config.settings import get_settings
from security.audit_logger import get_audit_logger


class VectorRecord(BaseModel):
    id: str
    text: str
    metadata: Dict[str, Any] = Field(default_factory=dict)
    vector: List[float] = Field(default_factory=list)


class SearchResult(BaseModel):
    id: str
    text: str
    score: float
    metadata: Dict[str, Any] = Field(default_factory=dict)


class BaseVectorStore(ABC):
    """Abstract interface for vector similarity databases."""

    @abstractmethod
    def add(self, doc_id: str, text: str, metadata: Optional[Dict[str, Any]] = None) -> None:
        pass

    @abstractmethod
    def search(self, query: str, top_k: int = 3) -> List[SearchResult]:
        pass

    @abstractmethod
    def delete(self, doc_id: str) -> bool:
        pass

    @abstractmethod
    def clear(self) -> None:
        pass


class LocalVectorStore(BaseVectorStore):
    """
    Local-first vector database using Cosine Similarity.
    Persists locally in data/memory/vector_index.json without requiring external network services.
    """

    def __init__(
        self,
        embedding_provider: Optional[BaseEmbeddingProvider] = None,
        index_file: Optional[Path] = None
    ):
        self.settings = get_settings()
        self._audit = get_audit_logger()
        self.embedding = embedding_provider or HashEmbeddingProvider()
        self.index_file = index_file or self.settings.resolve_path("data/memory/vector_index.json")
        self.records: Dict[str, VectorRecord] = {}
        self._load()

    def _load(self) -> None:
        if self.index_file.exists():
            try:
                with open(self.index_file, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                    for k, item in raw.items():
                        self.records[k] = VectorRecord(**item)
            except Exception as e:
                self._audit.error(f"Failed to load vector index: {e}")

    def _save(self) -> None:
        try:
            self.index_file.parent.mkdir(parents=True, exist_ok=True)
            with open(self.index_file, "w", encoding="utf-8") as f:
                dumpable = {k: v.model_dump() for k, v in self.records.items()}
                json.dump(dumpable, f, indent=2)
        except Exception as e:
            self._audit.error(f"Failed to persist vector index: {e}")

    def _cosine_similarity(self, v1: List[float], v2: List[float]) -> float:
        if not v1 or not v2 or len(v1) != len(v2):
            return 0.0
        dot = sum(a * b for a, b in zip(v1, v2))
        norm1 = math.sqrt(sum(a * a for a in v1))
        norm2 = math.sqrt(sum(b * b for b in v2))
        if norm1 == 0 or norm2 == 0:
            return 0.0
        return dot / (norm1 * norm2)

    def add(self, doc_id: str, text: str, metadata: Optional[Dict[str, Any]] = None) -> None:
        vec = self.embedding.embed_text(text)
        self.records[doc_id] = VectorRecord(
            id=doc_id,
            text=text,
            metadata=metadata or {},
            vector=vec
        )
        self._save()

    def search(self, query: str, top_k: int = 3) -> List[SearchResult]:
        if not self.records:
            return []

        q_vec = self.embedding.embed_text(query)
        scored: List[SearchResult] = []

        for rec in self.records.values():
            sim = self._cosine_similarity(q_vec, rec.vector)
            scored.append(SearchResult(
                id=rec.id,
                text=rec.text,
                score=round(sim, 4),
                metadata=rec.metadata
            ))

        scored.sort(key=lambda x: x.score, reverse=True)
        return scored[:top_k]

    def delete(self, doc_id: str) -> bool:
        if doc_id in self.records:
            del self.records[doc_id]
            self._save()
            return True
        return False

    def clear(self) -> None:
        self.records.clear()
        self._save()


_vector_store: Optional[LocalVectorStore] = None


def get_vector_store() -> LocalVectorStore:
    global _vector_store
    if _vector_store is None:
        _vector_store = LocalVectorStore()
    return _vector_store
