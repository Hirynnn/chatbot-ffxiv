"""Testes de integração local para VectorStore (ChromaDB) e FFXIVRAG (spoilers e fontes)."""

from pathlib import Path

from src.chatbot.rag import FFXIVRAG
from src.database.vector_store import VectorStore
from src.models import Expansion, KnowledgeDocument, SourceType


class DeterministicEmbedder:
    """Embedder determinístico leve para testes sem baixar modelo HuggingFace."""

    def encode(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            lower = text.lower()
            v0 = 1.0 if "emet" in lower or "amaurot" in lower else 0.1
            v1 = 1.0 if "meteion" in lower or "endsinger" in lower or "endwalker" in lower else 0.1
            v2 = 1.0 if "hydaelyn" in lower or "zodiark" in lower else 0.1
            vectors.append([v0, v1, v2, 0.5])
        return vectors


class MockLLM:
    """LLM simulado que registra o último prompt recebido."""

    def __init__(self) -> None:
        self.last_prompt: str = ""

    def generate(self, prompt: str, temperature: float = 0.2) -> str:
        self.last_prompt = prompt
        return "Resposta simulada baseada exclusivamente nas fontes."


def _build_test_docs() -> list[KnowledgeDocument]:
    return [
        KnowledgeDocument(
            id="wiki:emet",
            title="Emet-Selch",
            content="Emet-Selch is an Unsundered Ascian who recreated Amaurot in the Tempest.",
            source_type=SourceType.WIKI,
            source_id="Emet-Selch",
            source_url="https://ffxiv.gamerescape.com/wiki/Emet-Selch",
            expansion=Expansion.SHB,
            category="character",
        ),
        KnowledgeDocument(
            id="wiki:meteion",
            title="Meteion",
            content="Meteion became the Endsinger at the edge of the universe in Ultima Thule.",
            source_type=SourceType.WIKI,
            source_id="Meteion",
            source_url="https://ffxiv.gamerescape.com/wiki/Meteion",
            expansion=Expansion.EW,
            category="character",
        ),
    ]


def test_rag_blocks_future_expansion_spoilers_and_warns_user(tmp_path: Path) -> None:
    store = VectorStore(persist_dir=tmp_path / "chroma", embedder=DeterministicEmbedder())
    store.upsert_documents(_build_test_docs())

    llm = MockLLM()
    rag = FFXIVRAG(vector_store=store, llm_client=llm, top_k=5)

    # Usuário em Shadowbringers pergunta sobre Emet-Selch -> deve recuperar SHB e nunca EW
    resp_shb = rag.ask("Who is Emet-Selch in Amaurot?", max_expansion=Expansion.SHB)
    assert resp_shb.has_context is True
    assert "Meteion" not in llm.last_prompt
    assert any(s.title == "Emet-Selch" for s in resp_shb.sources)

    # Usuário em ARR pergunta sobre Meteion (Endwalker) -> deve avisar spoiler sem vazar conteúdo
    resp_arr = rag.ask("Who is Meteion and Endsinger?", max_expansion=Expansion.ARR)
    assert resp_arr.has_context is False
    assert resp_arr.spoiler_warning is not None
    assert "Endwalker" in resp_arr.spoiler_warning
    assert "Ultima Thule" not in resp_arr.answer


def test_rag_admits_when_base_is_empty(tmp_path: Path) -> None:
    store = VectorStore(persist_dir=tmp_path / "empty_chroma", embedder=DeterministicEmbedder())
    rag = FFXIVRAG(vector_store=store, llm_client=MockLLM())

    resp = rag.ask("Quem é Emet-Selch?", max_expansion=Expansion.DT)
    assert resp.has_context is False
    assert "Não encontrei informações suficientes" in resp.answer
