"""Banco vetorial local usando ChromaDB e embeddings via Sentence Transformers."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import chromadb
from chromadb.config import Settings as ChromaSettings

from src.config import get_settings
from src.models import Expansion, KnowledgeDocument

logger = logging.getLogger(__name__)
_PROPER_NAME_RE = re.compile(
    r"\b[A-ZÀ-ÖØ-Þ][a-zA-ZÀ-ÖØ-öø-ÿ]*(?:[-'][A-Za-zÀ-ÖØ-öø-ÿ]+)*(?:\s+[A-ZÀ-ÖØ-Þ][a-zA-ZÀ-ÖØ-öø-ÿ]*)*\b"
)
_QUESTION_WORDS = {"a", "as", "como", "com", "da", "das", "de", "do", "dos", "e", "em", "me", "o", "os", "para", "por", "qual", "quando", "quanto", "que", "quem", "se", "sobre"}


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

    def _encode_passages(self, texts: list[str]) -> list[list[float]]:
        if "e5" in self.embedding_model_name.lower():
            texts = [f"passage: {text}" for text in texts]
        return self.embedder.encode(texts)

    def _encode_query(self, query: str) -> list[float]:
        if "e5" in self.embedding_model_name.lower():
            query = f"query: {query}"
        return self.embedder.encode([query])[0]

    @staticmethod
    def _proper_names(query: str) -> list[str]:
        names = []
        for match in _PROPER_NAME_RE.finditer(query):
            value = match.group().strip()
            if value.casefold() not in _QUESTION_WORDS and len(value) > 1 and value not in names:
                names.append(value)
        return names

    def _exact_title_chunks(
        self,
        names: list[str],
        expansion_filter: dict[str, Any],
        category: str | None = None,
        query_terms: list[str] | None = None,
    ) -> list[list[RetrievedChunk]]:
        groups: list[list[RetrievedChunk]] = []
        for name in names:
            filters: list[dict[str, Any]] = [expansion_filter, {"title": {"$eq": name}}]
            if category:
                filters.append({"category": category})
            result = self.collection.get(
                where={"$and": filters},
                include=["documents", "metadatas"],
            )
            chunks = [
                RetrievedChunk(
                    id=doc_id,
                    content=result["documents"][idx] or "",
                    metadata=result["metadatas"][idx] or {},
                    distance=0.0,
                )
                for idx, doc_id in enumerate(result["ids"])
            ]
            terms = [term.casefold() for term in (query_terms or names)]
            chunks.sort(
                key=lambda chunk: (
                    -sum(chunk.content.casefold().count(term) for term in terms),
                    int(chunk.metadata.get("chunk_index", 0)),
                )
            )
            if chunks:
                groups.append(chunks)
        return groups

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
            embeddings = self._encode_passages(texts)

            self.collection.upsert(
                ids=ids,
                documents=texts,
                metadatas=metadatas,
                embeddings=embeddings,
            )
            total += len(batch)
            logger.info("Indexados %d/%d chunks no ChromaDB.", total, len(docs))

        return total

    def rebuild_documents(self, docs: list[KnowledgeDocument], batch_size: int = 64) -> int:
        """Reconstrói a coleção e o índice vetorial para substituir embeddings antigos."""
        self.client.delete_collection(name=self.COLLECTION_NAME)
        self.collection = self.client.create_collection(
            name=self.COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )
        return self.upsert_documents(docs, batch_size=batch_size)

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

        # Em nomes próprios explícitos, procurar também pelo título exato.
        # Isso evita que nomes raros sejam ocultados por semelhanças vetoriais fracas.
        names = self._proper_names(query)
        exact_groups = self._exact_title_chunks(names, where_filter, category, query_terms=names)
        if exact_groups:
            exact: list[RetrievedChunk] = []
            while len(exact) < top_k and any(exact_groups):
                for group in exact_groups:
                    if group and len(exact) < top_k:
                        exact.append(group.pop(0))
            return exact

        query_vec = self._encode_query(query)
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

        # A busca semântica atual tem recall alto, mas pode confundir personagens
        # quando não encontra o tema. Só sinalizamos spoilers após um título explícito.
        later_filter: dict[str, Any] = {"expansion_order": {"$gt": max_expansion.order}}
        blocked_expansions: list[str] = []
        for group in self._exact_title_chunks(self._proper_names(query), later_filter):
            for chunk in group:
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
