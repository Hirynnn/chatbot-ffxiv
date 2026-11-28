"""Testes para importação de diálogos e processamento de texto."""

import json
from pathlib import Path

from src.collectors.dialogues import DialogueCollector
from src.models import Expansion
from src.processing.text_processor import (
    TextProcessor,
    chunk_text,
    clean_game_text,
    clean_wikitext,
)


def test_clean_wikitext_and_game_text() -> None:
    raw_wiki = "{{Infobox|name=Test}} '''Emet-Selch''' is an [[Ascian|Unsundered Ascian]].<br/>"
    assert clean_wikitext(raw_wiki) == "Emet-Selch is an Unsundered Ascian."

    raw_game = "Remember<If(Equal(1,1))> us</If>, remember that we once lived."
    assert clean_game_text(raw_game) == "Remember us , remember that we once lived."


def test_chunk_text_splits_long_content_with_overlap() -> None:
    text = " ".join(["Eorzea"] * 200)
    chunks = chunk_text(text, chunk_size=200, overlap=40)
    assert len(chunks) > 2
    assert all(len(c) <= 200 for c in chunks)


def test_dialogue_collector_and_text_processor(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    processed_dir = tmp_path / "processed"
    dlg_dir = raw_dir / "dialogues"
    dlg_dir.mkdir(parents=True)

    csv_file = dlg_dir / "sample.csv"
    csv_file.write_text(
        "id,speaker,quest,expansion,location,dialogue_type,language,text\n"
        '1,Emet-Selch,The Dying Gasp,SHB,Amaurot,cutscene,en,"Remember that we once lived."\n',
        encoding="utf-8",
    )

    collector = DialogueCollector(output_dir=dlg_dir)
    summary = collector.ingest_paths([csv_file])
    assert summary["added"] == 1
    assert summary["total_dialogues"] == 1

    # Também cria um arquivo mínimo da Wiki para validar TextProcessor.process_all()
    wiki_dir = raw_dir / "wiki"
    wiki_dir.mkdir(parents=True)
    (wiki_dir / "pages.json").write_text(
        json.dumps(
            {
                "pages": {
                    "Amaurot": {
                        "pageid": 99,
                        "title": "Amaurot",
                        "url": "https://ffxiv.gamerescape.com/wiki/Amaurot",
                        "categories": ["Shadowbringers", "Regions"],
                        "wikitext": "'''Amaurot''' was the capital of the [[Ancients]].",
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    processor = TextProcessor(raw_dir=raw_dir, processed_dir=processed_dir)
    docs = processor.process_all()
    assert len(docs) == 2
    expansions = {doc.expansion for doc in docs}
    assert expansions == {Expansion.SHB}
