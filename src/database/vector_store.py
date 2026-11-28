"""Banco vetorial local usando ChromaDB e embeddings via Sentence Transformers."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import chromadb
from chromadb.config import Settings as ChromaSettings

from src.config import get_settings
from src.models import Expansion, KnowledgeDocument

logger = logging.getLogger(__name__)


class Embedder(Protocol):
    """Interface mínima para geração de embeddings (permite mocks nos testes)."""

    def encode(self, texts: list[str]) -> list[list[float]]: ...


class LocalSentenceEmbedder:
    """Wrapper para SentenceTransformer local."""

    def __init__(self, model_name: str) -> None:
        from sentence_transformers import SentenceTransformer

        try:
            self.model = SentenceTransformer(model_name, local_files_only=True)
        except Exception:
            self.model = SentenceTransformer(model_name)

    def encode(self, texts: list[str]) -> list[list[float]]:
        vectors = self.model.encode(texts, normalize_embeddings=True)
        return vectors.tolist()


@dataclass
class RetrievedChunk:
    """Trecho recuperado do ChromaDB com metadados e distância semântica."""

    id: str
    content: str
    metadata: dict[str, Any]
    distance: float


class VectorStore:
    """Gerencia indexação e busca semântica com filtragem de spoilers no ChromaDB."""

    COLLECTION_NAME = "ffxiv_knowledge"

    def __init__(
        self,
        persist_dir: Path | None = None,
        embedding_model: str | None = None,
        embedder: Embedder | None = None,
    ) -> None:
        settings = get_settings()
        self.persist_dir = persist_dir or settings.chroma_db_path
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.embedding_model_name = embedding_model or settings.embedding_model
        self._embedder = embedder

        self.client = chromadb.PersistentClient(
            path=str(self.persist_dir),
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        self.collection = self.client.get_or_create_collection(
            name=self.COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )

    @property
    def embedder(self) -> Embedder:
        if self._embedder is None:
            logger.info("Carregando modelo local de embeddings: %s", self.embedding_model_name)
            self._embedder = LocalSentenceEmbedder(self.embedding_model_name)
        return self._embedder

    def count(self) -> int:
        """Retorna o total de documentos indexados."""
        return self.collection.count()

    def upsert_documents(self, docs: list[KnowledgeDocument], batch_size: int = 64) -> int:
        """Insere ou atualiza documentos em lotes, evitando duplicações por ID."""
        if not docs:
            return 0

        total = 0
        for i in range(0, len(docs), batch_size):
            batch = docs[i : i + batch_size]
            ids = [doc.id for doc in batch]
            texts = [doc.content for doc in batch]
            metadatas = [doc.to_chroma_metadata() for doc in batch]
            embeddings = self.embedder.encode(texts)

            self.collection.upsert(
                ids=ids,
                documents=texts,
                metadatas=metadatas,
                embeddings=embeddings,
            )
            total += len(batch)
            logger.info("Indexados %d/%d chunks no ChromaDB.", total, len(docs))

        return total

    def search(
        self,
        query: str,
        max_expansion: Expansion,
        top_k: int = 5,
        category: str | None = None,
    ) -> list[RetrievedChunk]:
        """Busca trechos relevantes respeitando o limite de expansão (controle de spoilers)."""
        if self.count() == 0:
            return []

        where_filter: dict[str, Any] = {"expansion_order": {"$lte": max_expansion.order}}
        if category:
            where_filter = {
                "$and": [
                    {"expansion_order": {"$lte": max_expansion.order}},
                    {"category": category},
                ]
            }

        query_vec = self.embedder.encode([query])[0]
        results = self.collection.query(
            query_embeddings=[query_vec],
            n_results=top_k,
            where=where_filter,
        )

        return self._parse_query_results(results)

    def check_for_blocked_spoilers(
        self,
        query: str,
        max_expansion: Expansion,
        distance_threshold: float = 0.65,
    ) -> list[str]:
        """Verifica se existem documentos relevantes em expansões posteriores sem expor conteúdo."""
        if self.count() == 0 or max_expansion == Expansion.DT:
            return []

        query_vec = self.embedder.encode([query])[0]
        results = self.collection.query(
            query_embeddings=[query_vec],
            n_results=3,
            where={"expansion_order": {"$gt": max_expansion.order}},
        )
        chunks = self._parse_query_results(results)
        blocked_expansions: list[str] = []
        for chunk in chunks:
            if chunk.distance <= distance_threshold:
                exp_name = str(chunk.metadata.get("expansion_name", ""))
                if exp_name and exp_name not in blocked_expansions:
                    blocked_expansions.append(exp_name)
        return blocked_expansions

    @staticmethod
    def _parse_query_results(results: dict[str, Any]) -> list[RetrievedChunk]:
        ids = (results.get("ids") or [[]])[0]
        docs = (results.get("documents") or [[]])[0]
        metas = (results.get("metadatas") or [[]])[0]
        dists = (results.get("distances") or [[]])[0]

        parsed: list[RetrievedChunk] = []
        for idx, doc_id in enumerate(ids):
            parsed.append(
                RetrievedChunk(
                    id=doc_id,
                    content=docs[idx] if idx < len(docs) else "",
                    metadata=metas[idx] if idx < len(metas) else {},
                    distance=float(dists[idx]) if idx < len(dists) else 1.0,
                )
            )
        return parsed
