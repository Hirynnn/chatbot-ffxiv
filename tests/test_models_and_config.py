"""Testes unitários para configurações, expansões e modelos de documentos."""

import pytest

from src.config import Settings
from src.models import Expansion, KnowledgeDocument, SourceType


def test_expansion_chronological_order() -> None:
    orders = [e.order for e in Expansion]
    assert orders == [1, 2, 3, 4, 5, 6]
    assert Expansion.ARR.order < Expansion.HW.order < Expansion.SHB.order < Expansion.DT.order


def test_expansion_from_value_accepts_code_and_full_name() -> None:
    assert Expansion.from_value("shb") == Expansion.SHB
    assert Expansion.from_value("Shadowbringers") == Expansion.SHB
    assert Expansion.from_value("a realm reborn") == Expansion.ARR


def test_expansion_from_value_invalid_raises() -> None:
    with pytest.raises(ValueError):
        Expansion.from_value("InvalidExpansion")


def test_knowledge_document_syncs_expansion_order_and_chroma_metadata() -> None:
    doc = KnowledgeDocument(
        id="wiki:emet-selch",
        title="Emet-Selch",
        content="Emet-Selch is an Ascian of the Convocation of Fourteen.",
        source_type=SourceType.WIKI,
        source_id="Emet-Selch",
        source_url="https://ffxiv.gamerescape.com/wiki/Emet-Selch",
        expansion=Expansion.SHB,
        category="character",
        metadata={"speaker": "Emet-Selch", "patch": 5.0},
    )

    assert doc.expansion_order == 4
    meta = doc.to_chroma_metadata()
    assert meta["expansion"] == "SHB"
    assert meta["expansion_name"] == "Shadowbringers"
    assert meta["expansion_order"] == 4
    assert meta["source_type"] == "wiki"
    assert meta["patch"] == 5.0


def test_settings_loads_defaults() -> None:
    settings = Settings(_env_file=None)
    assert settings.default_max_expansion == Expansion.DT
    assert settings.chroma_db_path.name == "chroma_db"
