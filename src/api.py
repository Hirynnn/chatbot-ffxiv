"""API FastAPI e interface web do chatbot FFXIV AI.

Uso:
    python -m src.api
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path

import uvicorn
from fastapi import BackgroundTasks
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.chatbot.gemini import GeminiConfigError
from src.chatbot.rag import FFXIVRAG
from src.config import get_settings
from src.models import Expansion
from src.knowledge_refresh import knowledge_refresh

STATIC_DIR = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Atualiza a base se necessário e pré-carrega o modelo de embeddings."""
    rag = get_rag()
    if knowledge_refresh.is_due():
        knowledge_refresh.refresh(rag.vector_store)
    _ = rag.vector_store.embedder
    yield


app = FastAPI(title="Y'shtola AI Helper", version="0.1.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class ChatRequest(BaseModel):
    """Payload de pergunta enviado pela interface web."""

    question: str = Field(..., min_length=1, max_length=2000)
    max_expansion: str = Field(default="DT")


class SourceDTO(BaseModel):
    """Referência de fonte serializada para o frontend."""

    title: str
    source_type: str
    source_id: str
    expansion: str
    source_url: str | None = None


class ChatResponse(BaseModel):
    """Resposta do chatbot para a interface web."""

    answer: str
    max_expansion: str
    max_expansion_name: str
    spoiler_warning: str | None = None
    sources: list[SourceDTO] = Field(default_factory=list)


@lru_cache
def get_rag() -> FFXIVRAG:
    """Instância única do motor RAG (reutiliza ChromaDB e modelo de embeddings em memória)."""
    return FFXIVRAG()


@app.get("/")
def serve_index() -> FileResponse:
    """Serve a interface web principal do FFXIV AI."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
def health() -> dict[str, object]:
    """Retorna o estado da API e total de documentos indexados."""
    rag = get_rag()
    settings = get_settings()
    return {
        "status": "ok",
        "indexed_chunks": rag.vector_store.count(),
        "default_expansion": settings.default_max_expansion.value,
        "knowledge_refresh": knowledge_refresh.status(),
    }


@app.post("/api/refresh", status_code=202)
def refresh_knowledge(background_tasks: BackgroundTasks) -> dict[str, object]:
    """Agenda uma reindexação manual das fontes locais."""
    rag = get_rag()
    if knowledge_refresh.status()["state"] == "running":
        return knowledge_refresh.status()
    background_tasks.add_task(knowledge_refresh.refresh, rag.vector_store, force=True)
    return {"state": "running", "message": "Atualização da base iniciada."}


@app.get("/api/refresh/status")
def refresh_status() -> dict[str, object]:
    """Retorna o estado da reindexação local."""
    return knowledge_refresh.status()


@app.post("/api/chat", response_model=ChatResponse)
def chat(payload: ChatRequest) -> ChatResponse:
    """Processa uma pergunta no pipeline RAG com controle de spoilers."""
    try:
        exp = Expansion.from_value(payload.max_expansion)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    rag = get_rag()
    try:
        resp = rag.ask(payload.question.strip(), max_expansion=exp)
    except GeminiConfigError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Erro ao consultar o modelo Gemini: {exc}",
        ) from exc

    return ChatResponse(
        answer=resp.answer,
        max_expansion=resp.max_expansion.value,
        max_expansion_name=resp.max_expansion.full_name,
        spoiler_warning=resp.spoiler_warning,
        sources=[
            SourceDTO(
                title=s.title,
                source_type=s.source_type,
                source_id=s.source_id,
                expansion=s.expansion,
                source_url=s.source_url,
            )
            for s in resp.sources
        ],
    )


def main() -> None:
    uvicorn.run("src.api:app", host="127.0.0.1", port=8000, reload=False)


if __name__ == "__main__":
    main()
