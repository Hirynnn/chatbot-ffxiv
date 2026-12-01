"""Orquestrador RAG: recuperação no ChromaDB, controle de spoilers e geração via Gemini."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from src.chatbot.gemini import GeminiClient
from src.chatbot.prompts import build_user_prompt
from src.config import get_settings
from src.database.vector_store import RetrievedChunk, VectorStore
from src.models import Expansion


class LLMClient(Protocol):
    """Interface mínima para geração de texto (permite mocks nos testes)."""

    def generate(self, prompt: str, temperature: float = 0.2) -> str: ...


@dataclass
class SourceReference:
    """Referência estruturada de uma fonte utilizada na resposta."""

    title: str
    source_type: str
    source_id: str
    expansion: str
    source_url: str | None = None


@dataclass
class RAGResponse:
    """Resposta completa do sistema RAG com fontes e status de spoiler."""

    answer: str
    max_expansion: Expansion
    sources: list[SourceReference] = field(default_factory=list)
    spoiler_warning: str | None = None
    has_context: bool = True


class FFXIVRAG:
    """Pipeline Retrieval-Augmented Generation com filtragem estrita de spoilers."""

    def __init__(
        self,
        vector_store: VectorStore | None = None,
        llm_client: LLMClient | None = None,
        top_k: int = 5,
    ) -> None:
        self.vector_store = vector_store or VectorStore()
        self.llm_client = llm_client or GeminiClient()
        self.top_k = top_k

    def ask(
        self,
        question: str,
        max_expansion: Expansion | None = None,
        category: str | None = None,
    ) -> RAGResponse:
        """Responde uma pergunta consultando o ChromaDB até a expansão permitida."""
        settings = get_settings()
        limit_exp = max_expansion or settings.default_max_expansion

        chunks = self.vector_store.search(
            query=question,
            max_expansion=limit_exp,
            top_k=self.top_k,
            category=category,
        )
        chunks = [
            chunk for chunk in chunks
            if chunk.distance <= settings.retrieval_max_distance
        ]
        blocked_exps = self.vector_store.check_for_blocked_spoilers(
            query=question,
            max_expansion=limit_exp,
        )

        spoiler_warning: str | None = None
        if blocked_exps:
            spoiler_warning = (
                f"Aviso de spoiler: existem informações relevantes sobre essa pergunta em "
                f"{', '.join(blocked_exps)}, acima do seu limite atual ({limit_exp.full_name})."
            )

        if not chunks:
            if spoiler_warning:
                return RAGResponse(
                    answer=(
                        f"{spoiler_warning}\n"
                        "Como o seu limite está configurado para evitar spoilers posteriores, "
                        "não posso revelar esses acontecimentos."
                    ),
                    max_expansion=limit_exp,
                    spoiler_warning=spoiler_warning,
                    has_context=False,
                )
            return RAGResponse(
                answer=(
                    "Não encontrei fontes suficientemente relacionadas na base de conhecimento "
                    "local para responder com segurança. Você pode atualizar a base e tentar "
                    "novamente."
                ),
                max_expansion=limit_exp,
                has_context=False,
            )

        prompt = build_user_prompt(
            question=question,
            chunks=chunks,
            max_expansion=limit_exp,
            blocked_expansions=blocked_exps,
        )
        answer = self.llm_client.generate(prompt)

        return RAGResponse(
            answer=answer,
            max_expansion=limit_exp,
            sources=self._extract_sources(chunks),
            spoiler_warning=spoiler_warning,
            has_context=True,
        )

    @staticmethod
    def _extract_sources(chunks: list[RetrievedChunk]) -> list[SourceReference]:
        seen: set[tuple[str, str]] = set()
        refs: list[SourceReference] = []
        for chunk in chunks:
            meta = chunk.metadata
            src_type = str(meta.get("source_type", "unknown"))
            src_id = str(meta.get("source_id", chunk.id))
            key = (src_type, src_id)
            if key in seen:
                continue
            seen.add(key)
            refs.append(
                SourceReference(
                    title=str(meta.get("title", "Sem título")),
                    source_type=src_type,
                    source_id=src_id,
                    expansion=str(meta.get("expansion_name", meta.get("expansion", ""))),
                    source_url=meta.get("source_url"),
                )
            )
        return refs
