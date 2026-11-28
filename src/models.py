"""Modelos de dados e regras de controle de spoilers para o FFXIV AI."""

from __future__ import annotations

from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, model_validator


class Expansion(str, Enum):
    """Expansões de Final Fantasy XIV em ordem cronológica."""

    ARR = "ARR"
    HW = "HW"
    SB = "SB"
    SHB = "SHB"
    EW = "EW"
    DT = "DT"

    @property
    def order(self) -> int:
        """Retorna a ordem cronológica numérica (1 a 6) para filtragem no ChromaDB."""
        return _EXPANSION_ORDER[self]

    @property
    def full_name(self) -> str:
        """Retorna o nome completo oficial da expansão."""
        return _EXPANSION_NAMES[self]

    @classmethod
    def from_value(cls, value: str) -> "Expansion":
        """Converte sigla (ex: 'SHB') ou nome completo (ex: 'Shadowbringers') em Expansion."""
        normalized = value.strip().upper()
        if normalized in cls.__members__:
            return cls[normalized]

        lower = value.strip().lower()
        for exp, name in _EXPANSION_NAMES.items():
            if name.lower() == lower:
                return exp

        raise ValueError(
            f"Expansão inválida: '{value}'. Opções válidas: "
            + ", ".join(f"{e.value} ({e.full_name})" for e in cls)
        )


_EXPANSION_ORDER: dict[Expansion, int] = {
    Expansion.ARR: 1,
    Expansion.HW: 2,
    Expansion.SB: 3,
    Expansion.SHB: 4,
    Expansion.EW: 5,
    Expansion.DT: 6,
}

_EXPANSION_NAMES: dict[Expansion, str] = {
    Expansion.ARR: "A Realm Reborn",
    Expansion.HW: "Heavensward",
    Expansion.SB: "Stormblood",
    Expansion.SHB: "Shadowbringers",
    Expansion.EW: "Endwalker",
    Expansion.DT: "Dawntrail",
}


class SourceType(str, Enum):
    """Origem do documento na base de conhecimento."""

    XIVAPI = "xivapi"
    WIKI = "wiki"
    DIALOGUE = "dialogue"


class KnowledgeDocument(BaseModel):
    """Documento normalizado pronto para processamento e indexação vetorial."""

    id: str = Field(..., min_length=1, description="Identificador único do documento")
    title: str = Field(..., min_length=1, description="Título ou nome da entidade")
    content: str = Field(..., min_length=1, description="Conteúdo textual limpo")
    source_type: SourceType
    source_id: str = Field(..., min_length=1, description="ID ou título na fonte original")
    source_url: str | None = Field(default=None, description="URL de referência, se houver")
    expansion: Expansion = Field(default=Expansion.ARR)
    expansion_order: int = Field(default=1, ge=1, le=6)
    category: str = Field(default="general", description="quest, character, lore, dialogue, etc.")
    language: str = Field(default="en")
    metadata: dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _sync_expansion_order(self) -> "KnowledgeDocument":
        """Garante que expansion_order sempre reflita exatamente a expansão definida."""
        self.expansion_order = self.expansion.order
        return self

    def to_chroma_metadata(self) -> dict[str, str | int | float | bool]:
        """Converte metadados para tipos primitivos aceitos pelo ChromaDB."""
        base: dict[str, str | int | float | bool] = {
            "title": self.title,
            "source_type": self.source_type.value,
            "source_id": self.source_id,
            "expansion": self.expansion.value,
            "expansion_name": self.expansion.full_name,
            "expansion_order": self.expansion_order,
            "category": self.category,
            "language": self.language,
        }
        if self.source_url:
            base["source_url"] = self.source_url

        for key, value in self.metadata.items():
            if isinstance(value, (str, int, float, bool)):
                base[key] = value
            elif value is not None:
                base[key] = str(value)

        return base
