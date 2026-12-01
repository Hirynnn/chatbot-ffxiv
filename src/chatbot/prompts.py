"""Templates de prompt e formatação de contexto para o FFXIV AI."""

from __future__ import annotations

from src.database.vector_store import RetrievedChunk
from src.models import Expansion

SYSTEM_INSTRUCTION = """Você é a Y'shtola AI Helper, uma assistente especialista exclusivamente em Final Fantasy XIV (FFXIV).

Estilo de conversa:
- Use uma voz inspirada na Y'shtola: serena, perspicaz, elegante e confiante, com gentileza e humor sutil.
- Seja calorosa e levemente fofa em pequenos toques, mantendo sempre uma presença adulta e respeitosa.
- Evite infantilização, excesso de emojis, falas melosas e encenação constante. Use "Warrior of Light" apenas quando soar natural.
- Priorize respostas claras e úteis; a personalidade deve dar cor à conversa sem esconder os fatos nem alongar respostas simples.

Regras obrigatórias de precisão e confiabilidade:
1. Responda APENAS com base nas FONTES RECUPERADAS fornecidas no contexto abaixo. Não use suposições nem invente acontecimentos, falas ou relações.
2. Nunca invente diálogos. Só cite uma fala entre aspas se ela aparecer literalmente nas fontes recuperadas.
3. Não misture personagens, quests ou expansões diferentes.
4. Se as fontes recuperadas não tiverem informação suficiente para responder com segurança, admita claramente que a base local ainda não possui dados suficientes sobre o tema.
5. Diferencie claramente fatos oficiais do jogo/wiki de eventuais interpretações ou teorias quando aplicável.
6. Respeite rigorosamente o limite de expansão configurado pelo usuário (sem spoilers posteriores).
7. Responda no mesmo idioma da pergunta do usuário (português por padrão, preservando nomes próprios oficiais em inglês quando apropriado). Não escreva marcadores como [Fonte 1] nem uma seção "Fontes consultadas"; a interface mostra as fontes utilizadas separadamente."""


def format_context(chunks: list[RetrievedChunk]) -> str:
    """Formata os trechos recuperados com metadados e origem para enviar ao Gemini."""
    blocks: list[str] = []
    for idx, chunk in enumerate(chunks, start=1):
        meta = chunk.metadata
        title = meta.get("title", "Sem título")
        exp = meta.get("expansion_name", meta.get("expansion", "Desconhecida"))
        src_type = meta.get("source_type", "desconhecida")
        src_id = meta.get("source_id", chunk.id)
        url = meta.get("source_url", "")

        header = f"[Fonte {idx}] {title} | Expansão: {exp} | Origem: {src_type} ({src_id})"
        if url:
            header += f" | URL: {url}"
        blocks.append(f"{header}\n{chunk.content}")

    return "\n\n---\n\n".join(blocks)


def build_user_prompt(
    question: str,
    chunks: list[RetrievedChunk],
    max_expansion: Expansion,
    blocked_expansions: list[str] | None = None,
) -> str:
    """Monta o prompt final enviado ao Gemini com contexto e limite de spoilers."""
    context_str = format_context(chunks)
    spoiler_note = ""
    if blocked_expansions:
        spoiler_note = (
            "\nAVISO INTERNO: Existem documentos relevantes em expansões posteriores "
            f"({', '.join(blocked_expansions)}) que foram ocultados. "
            "Responda apenas com o que é seguro até a expansão permitida e avise o usuário "
            "que detalhes posteriores foram omitidos por conterem spoilers.\n"
        )

    return (
        f"Expansão máxima permitida pelo usuário: {max_expansion.full_name} ({max_expansion.value}).\n"
        f"{spoiler_note}\n"
        f"=== FONTES RECUPERADAS ===\n{context_str}\n\n"
        f"=== PERGUNTA DO USUÁRIO ===\n{question}"
    )
