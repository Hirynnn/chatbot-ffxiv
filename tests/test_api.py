"""Testes para a API FastAPI e interface web do FFXIV AI."""

from fastapi.testclient import TestClient

from src.api import app, get_rag
from src.chatbot.rag import RAGResponse, SourceReference
from src.models import Expansion


class _DummyVectorStore:
    embedder = None

    def count(self) -> int:
        return 42


class _DummyRAG:
    vector_store = _DummyVectorStore()

    def ask(self, question: str, max_expansion: Expansion | None = None) -> RAGResponse:
        exp = max_expansion or Expansion.DT
        return RAGResponse(
            answer=f"Resposta para: {question}",
            max_expansion=exp,
            sources=[
                SourceReference(
                    title="Emet-Selch",
                    source_type="wiki",
                    source_id="Emet-Selch",
                    expansion="Shadowbringers",
                    source_url="https://ffxiv.consolegameswiki.com/wiki/Emet-Selch",
                )
            ],
        )


def test_api_serves_ui_health_and_chat() -> None:
    app.dependency_overrides = {}
    get_rag.cache_clear()

    from src import api as api_module

    original_get_rag = api_module.get_rag
    api_module.get_rag = lambda: _DummyRAG()  # type: ignore[assignment]
    try:
        client = TestClient(app)

        home = client.get("/")
        assert home.status_code == 200
        assert "FFXIV AI" in home.text

        health = client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["indexed_chunks"] == 42

        chat = client.post(
            "/api/chat",
            json={"question": "Quem é Emet-Selch?", "max_expansion": "SHB"},
        )
        assert chat.status_code == 200
        data = chat.json()
        assert data["max_expansion"] == "SHB"
        assert data["sources"][0]["title"] == "Emet-Selch"
    finally:
        api_module.get_rag = original_get_rag
