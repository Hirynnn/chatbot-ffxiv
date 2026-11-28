"""Processador de textos: limpeza, normalização em KnowledgeDocument e chunking.

Uso pela linha de comando (processa dados brutos e indexa no ChromaDB):
    python -m src.processing.text_processor
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

from src.config import get_settings
from src.models import Expansion, KnowledgeDocument, SourceType

logger = logging.getLogger(__name__)

_TAG_RE = re.compile(r"<[^>]+>")
_TEMPLATE_RE = re.compile(r"\{\{[^{}]*\}\}")
_WIKI_LINK_PIPE_RE = re.compile(r"\[\[[^|\]]+\|([^\]]+)\]\]")
_WIKI_LINK_SIMPLE_RE = re.compile(r"\[\[([^\]]+)\]\]")
_MULTI_SPACE_RE = re.compile(r"[ \t]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")


def clean_wikitext(raw: str) -> str:
    """Remove marcações básicas de MediaWiki preservando o texto legível."""
    text = raw
    # Remove templates simples iterativamente (até 3 níveis)
    for _ in range(3):
        text = _TEMPLATE_RE.sub("", text)
    text = _WIKI_LINK_PIPE_RE.sub(r"\1", text)
    text = _WIKI_LINK_SIMPLE_RE.sub(r"\1", text)
    text = re.sub(r"'{2,3}", "", text)
    text = re.sub(r"^=+\s*(.*?)\s*=+$", r"\1", text, flags=re.MULTILINE)
    text = _TAG_RE.sub(" ", text)
    text = _MULTI_SPACE_RE.sub(" ", text)
    text = _MULTI_NEWLINE_RE.sub("\n\n", text)
    return text.strip()


def clean_game_text(raw: str) -> str:
    """Limpa tags de controle comuns em strings do cliente de FFXIV."""
    text = _TAG_RE.sub(" ", raw)
    text = _MULTI_SPACE_RE.sub(" ", text)
    return text.strip()


def infer_expansion_from_categories(categories: list[str], fallback: Expansion = Expansion.ARR) -> Expansion:
    """Infere a expansão a partir de categorias da Wiki ou metadados."""
    joined = " ".join(categories).lower()
    checks = [
        ("dawntrail", Expansion.DT),
        ("endwalker", Expansion.EW),
        ("shadowbringers", Expansion.SHB),
        ("stormblood", Expansion.SB),
        ("heavensward", Expansion.HW),
        ("a realm reborn", Expansion.ARR),
    ]
    for keyword, exp in checks:
        if keyword in joined:
            return exp
    return fallback


def chunk_text(text: str, chunk_size: int = 900, overlap: int = 150) -> list[str]:
    """Divide textos longos em blocos com sobreposição preservando limites de palavras."""
    cleaned = text.strip()
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    chunks: list[str] = []
    start = 0
    length = len(cleaned)

    while start < length:
        end = min(start + chunk_size, length)
        if end < length:
            split_at = cleaned.rfind(" ", start + chunk_size // 2, end)
            if split_at > start:
                end = split_at

        piece = cleaned[start:end].strip()
        if piece:
            chunks.append(piece)

        if end >= length:
            break
        start = max(end - overlap, start + 1)

    return chunks


def _split_document(doc: KnowledgeDocument, chunk_size: int = 900, overlap: int = 150) -> list[KnowledgeDocument]:
    pieces = chunk_text(doc.content, chunk_size=chunk_size, overlap=overlap)
    if len(pieces) <= 1:
        return [doc]

    return [
        doc.model_copy(
            update={
                "id": f"{doc.id}#chunk-{idx}",
                "content": piece,
                "metadata": {**doc.metadata, "chunk_index": idx, "chunk_total": len(pieces)},
            }
        )
        for idx, piece in enumerate(pieces)
    ]


class TextProcessor:
    """Converte arquivos brutos (XIVAPI, Wiki, Diálogos) em KnowledgeDocuments processados."""

    def __init__(self, raw_dir: Path | None = None, processed_dir: Path | None = None) -> None:
        settings = get_settings()
        self.raw_dir = raw_dir or settings.data_raw_dir
        self.processed_dir = processed_dir or settings.data_processed_dir
        self.processed_dir.mkdir(parents=True, exist_ok=True)

    def process_xivapi(self) -> list[KnowledgeDocument]:
        """Normaliza planilhas coletadas da XIVAPI v2."""
        xivapi_dir = self.raw_dir / "xivapi"
        if not xivapi_dir.exists():
            return []

        docs: list[KnowledgeDocument] = []
        for path in sorted(xivapi_dir.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            sheet = data.get("sheet", path.stem)
            rows: dict[str, Any] = data.get("rows", {})

            for row_id, row in rows.items():
                fields = row.get("fields", {})
                doc = self._xivapi_row_to_doc(sheet, row_id, fields)
                if doc:
                    docs.extend(_split_document(doc))

        self._save_processed(self.processed_dir / "quests" / "xivapi_docs.json", docs)
        return docs

    def _xivapi_row_to_doc(self, sheet: str, row_id: str, fields: dict[str, Any]) -> KnowledgeDocument | None:
        if sheet == "Quest":
            name = str(fields.get("Name") or "").strip()
            if not name:
                return None
            exp_name = fields.get("Expansion", {}).get("fields", {}).get("Name", "A Realm Reborn")
            try:
                expansion = Expansion.from_value(exp_name)
            except ValueError:
                expansion = Expansion.ARR
            place = fields.get("PlaceName", {}).get("fields", {}).get("Name", "")
            genre = fields.get("JournalGenre", {}).get("fields", {}).get("Name", "")
            content = f"Quest: {name}. Expansion: {expansion.full_name}."
            if place:
                content += f" Location: {place}."
            if genre:
                content += f" Category: {genre}."
            return KnowledgeDocument(
                id=f"xivapi:Quest:{row_id}",
                title=name,
                content=content,
                source_type=SourceType.XIVAPI,
                source_id=f"Quest:{row_id}",
                source_url=f"https://v2.xivapi.com/api/sheet/Quest/{row_id}",
                expansion=expansion,
                category="quest",
                metadata={"place": place, "genre": genre},
            )

        if sheet == "ClassJob":
            name = str(fields.get("Name") or "").strip()
            if not name:
                return None
            abbr = fields.get("Abbreviation", "")
            lvl = fields.get("StartingLevel", "")
            content = f"Job/Class: {name} ({abbr}). Starting level: {lvl}."
            return KnowledgeDocument(
                id=f"xivapi:ClassJob:{row_id}",
                title=name,
                content=content,
                source_type=SourceType.XIVAPI,
                source_id=f"ClassJob:{row_id}",
                source_url=f"https://v2.xivapi.com/api/sheet/ClassJob/{row_id}",
                expansion=Expansion.ARR,
                category="job",
                metadata={"abbreviation": abbr},
            )

        if sheet == "Action":
            name = str(fields.get("Name") or "").strip()
            if not name:
                return None
            job = fields.get("ClassJob", {}).get("fields", {}).get("Name", "")
            lvl = fields.get("ClassJobLevel", "")
            content = f"Action/Ability: {name}."
            if job:
                content += f" Job: {job}."
            if lvl:
                content += f" Learned at level: {lvl}."
            return KnowledgeDocument(
                id=f"xivapi:Action:{row_id}",
                title=name,
                content=content,
                source_type=SourceType.XIVAPI,
                source_id=f"Action:{row_id}",
                source_url=f"https://v2.xivapi.com/api/sheet/Action/{row_id}",
                expansion=Expansion.ARR,
                category="action",
                metadata={"job": job},
            )

        if sheet == "Item":
            name = str(fields.get("Name") or "").strip()
            if not name:
                return None
            desc = clean_game_text(str(fields.get("Description") or ""))
            ui_cat = fields.get("ItemUICategory", {}).get("fields", {}).get("Name", "")
            content = f"Item: {name}."
            if ui_cat:
                content += f" Type: {ui_cat}."
            if desc:
                content += f" Description: {desc}"
            return KnowledgeDocument(
                id=f"xivapi:Item:{row_id}",
                title=name,
                content=content,
                source_type=SourceType.XIVAPI,
                source_id=f"Item:{row_id}",
                source_url=f"https://v2.xivapi.com/api/sheet/Item/{row_id}",
                expansion=Expansion.ARR,
                category="item",
            )

        if sheet == "ENpcResident":
            name = str(fields.get("Singular") or "").strip()
            if not name:
                return None
            title = str(fields.get("Title") or "").strip()
            content = f"NPC: {name}." + (f" Title: {title}." if title else "")
            return KnowledgeDocument(
                id=f"xivapi:ENpcResident:{row_id}",
                title=name,
                content=content,
                source_type=SourceType.XIVAPI,
                source_id=f"ENpcResident:{row_id}",
                source_url=f"https://v2.xivapi.com/api/sheet/ENpcResident/{row_id}",
                expansion=Expansion.ARR,
                category="character",
            )

        return None

    def process_wiki(self) -> list[KnowledgeDocument]:
        """Normaliza artigos coletados da Gamer Escape Wiki."""
        wiki_file = self.raw_dir / "wiki" / "pages.json"
        if not wiki_file.exists():
            return []

        data = json.loads(wiki_file.read_text(encoding="utf-8"))
        pages: dict[str, Any] = data.get("pages", {})
        docs: list[KnowledgeDocument] = []

        for title, page in pages.items():
            cleaned = clean_wikitext(page.get("wikitext", ""))
            if not cleaned:
                continue
            categories = page.get("categories", [])
            expansion = infer_expansion_from_categories(categories)
            base_doc = KnowledgeDocument(
                id=f"wiki:{page.get('pageid', title)}",
                title=title,
                content=f"{title}\n\n{cleaned}",
                source_type=SourceType.WIKI,
                source_id=title,
                source_url=page.get("url"),
                expansion=expansion,
                category="lore",
                metadata={"categories": ", ".join(categories[:10])},
            )
            docs.extend(_split_document(base_doc))

        self._save_processed(self.processed_dir / "lore" / "wiki_docs.json", docs)
        return docs

    def process_dialogues(self) -> list[KnowledgeDocument]:
        """Normaliza diálogos importados em data/raw/dialogues/normalized_dialogues.json."""
        dlg_file = self.raw_dir / "dialogues" / "normalized_dialogues.json"
        if not dlg_file.exists():
            return []

        data = json.loads(dlg_file.read_text(encoding="utf-8"))
        dialogues: dict[str, Any] = data.get("dialogues", {})
        docs: list[KnowledgeDocument] = []

        for dlg_id, rec in dialogues.items():
            text = clean_game_text(rec.get("text", ""))
            if not text:
                continue
            speaker = rec.get("speaker", "Unknown")
            quest = rec.get("quest_name", "")
            location = rec.get("location", "")
            expansion = Expansion.from_value(rec.get("expansion", "ARR"))

            header = f"{speaker}"
            if quest:
                header += f" (Quest: {quest})"
            if location:
                header += f" [{location}]"
            content = f"{header}: \"{text}\""

            base_doc = KnowledgeDocument(
                id=dlg_id,
                title=f"{speaker} - {quest or 'Dialogue'}",
                content=content,
                source_type=SourceType.DIALOGUE,
                source_id=rec.get("source_id", dlg_id),
                expansion=expansion,
                category="dialogue",
                language=rec.get("language", "en"),
                metadata={
                    "speaker": speaker,
                    "quest_name": quest,
                    "location": location,
                    "dialogue_type": rec.get("dialogue_type", "dialogue"),
                },
            )
            docs.extend(_split_document(base_doc))

        self._save_processed(self.processed_dir / "dialogues" / "dialogue_docs.json", docs)
        return docs

    def process_all(self) -> list[KnowledgeDocument]:
        """Processa todas as fontes disponíveis e retorna a lista consolidada."""
        all_docs: list[KnowledgeDocument] = []
        all_docs.extend(self.process_xivapi())
        all_docs.extend(self.process_wiki())
        all_docs.extend(self.process_dialogues())
        logger.info("Total de documentos/chunks processados: %d", len(all_docs))
        return all_docs

    def _save_processed(self, path: Path, docs: list[KnowledgeDocument]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = [doc.model_dump(mode="json") for doc in docs]
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    from src.database.vector_store import VectorStore

    processor = TextProcessor()
    docs = processor.process_all()
    if not docs:
        logger.info("Nenhum documento encontrado em data/raw/. Execute os coletores primeiro.")
        return

    store = VectorStore()
    indexed = store.upsert_documents(docs)
    logger.info("Indexação concluída: %d documentos no ChromaDB.", indexed)


if __name__ == "__main__":
    main()
