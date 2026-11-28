"""Coletor e normalizador de diálogos a partir de dumps CSV/JSON (Lumina / SaintCoinach / Datamining).

Uso pela linha de comando:
    python -m src.collectors.dialogues --input data/raw/dialogues/sample.csv
    python -m src.collectors.dialogues --input-dir data/raw/dialogues
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
from pathlib import Path
from typing import Any

from src.config import get_settings
from src.models import Expansion

logger = logging.getLogger(__name__)


def _normalize_expansion(raw_value: str | None) -> str:
    if not raw_value:
        return Expansion.ARR.value
    try:
        return Expansion.from_value(raw_value).value
    except ValueError:
        return Expansion.ARR.value


class DialogueCollector:
    """Importa e normaliza arquivos CSV/JSON de diálogos locais sem inventar falas."""

    def __init__(self, output_dir: Path | None = None) -> None:
        settings = get_settings()
        self.output_dir = output_dir or (settings.data_raw_dir / "dialogues")
        self.output_dir.mkdir(parents=True, exist_ok=True)

    @property
    def storage_path(self) -> Path:
        return self.output_dir / "normalized_dialogues.json"

    def _load_existing(self) -> dict[str, dict[str, Any]]:
        if not self.storage_path.exists():
            return {}
        with self.storage_path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        return data.get("dialogues", {})

    def _save_atomic(self, dialogues_by_id: dict[str, dict[str, Any]]) -> Path:
        tmp_path = self.storage_path.with_suffix(".json.tmp")
        payload = {"source": "community_dialogue_dumps", "dialogues": dialogues_by_id}
        with tmp_path.open("w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        tmp_path.replace(self.storage_path)
        return self.storage_path

    def parse_csv_file(self, csv_path: Path) -> list[dict[str, Any]]:
        """Lê um CSV de diálogos (Lumina/SaintCoinach/custom) preservando metadados."""
        records: list[dict[str, Any]] = []
        with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for idx, row in enumerate(reader, start=1):
                text = (row.get("text") or row.get("Text") or row.get("dialogue") or "").strip()
                if not text:
                    continue

                speaker = (row.get("speaker") or row.get("Speaker") or row.get("npc") or "Unknown").strip()
                quest = (row.get("quest") or row.get("Quest") or row.get("quest_name") or "").strip()
                expansion = _normalize_expansion(row.get("expansion") or row.get("Expansion"))
                location = (row.get("location") or row.get("Location") or "").strip()
                dialogue_type = (row.get("dialogue_type") or row.get("type") or "dialogue").strip()
                language = (row.get("language") or row.get("lang") or "en").strip()
                source_id = (row.get("id") or row.get("ID") or f"{csv_path.stem}:{idx}").strip()

                records.append(
                    {
                        "id": f"dlg:{source_id}",
                        "source_id": source_id,
                        "speaker": speaker,
                        "quest_name": quest,
                        "expansion": expansion,
                        "location": location,
                        "dialogue_type": dialogue_type,
                        "language": language,
                        "text": text,
                        "origin_file": csv_path.name,
                    }
                )
        return records

    def parse_json_file(self, json_path: Path) -> list[dict[str, Any]]:
        """Lê um JSON (lista de objetos ou {'dialogues': [...]}) preservando metadados."""
        with json_path.open("r", encoding="utf-8") as f:
            raw = json.load(f)

        items = raw.get("dialogues", []) if isinstance(raw, dict) else raw
        if not isinstance(items, list):
            return []

        records: list[dict[str, Any]] = []
        for idx, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                continue
            text = str(item.get("text") or item.get("dialogue") or "").strip()
            if not text:
                continue

            source_id = str(item.get("source_id") or item.get("id") or f"{json_path.stem}:{idx}")
            records.append(
                {
                    "id": f"dlg:{source_id}",
                    "source_id": source_id,
                    "speaker": str(item.get("speaker") or "Unknown").strip(),
                    "quest_name": str(item.get("quest_name") or item.get("quest") or "").strip(),
                    "expansion": _normalize_expansion(item.get("expansion")),
                    "location": str(item.get("location") or "").strip(),
                    "dialogue_type": str(item.get("dialogue_type") or "dialogue").strip(),
                    "language": str(item.get("language") or "en").strip(),
                    "text": text,
                    "origin_file": json_path.name,
                }
            )
        return records

    def ingest_paths(self, paths: list[Path]) -> dict[str, Any]:
        """Importa e consolida múltiplos arquivos CSV/JSON de forma idempotente."""
        existing = self._load_existing()
        added = 0

        for path in paths:
            if path.name == self.storage_path.name:
                continue
            suffix = path.suffix.lower()
            if suffix == ".csv":
                parsed = self.parse_csv_file(path)
            elif suffix == ".json":
                parsed = self.parse_json_file(path)
            else:
                logger.warning("Formato ignorado em '%s' (use .csv ou .json).", path)
                continue

            for rec in parsed:
                if rec["id"] not in existing:
                    added += 1
                existing[rec["id"]] = rec

            logger.info("[Dialogues] Processado '%s': %d falas válidas.", path.name, len(parsed))

        self._save_atomic(existing)
        return {
            "added": added,
            "total_dialogues": len(existing),
            "output_file": str(self.storage_path),
        }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Importador local de diálogos (CSV/JSON)")
    parser.add_argument("--input", type=Path, default=None, help="Arquivo CSV ou JSON específico")
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=None,
        help="Diretório com dumps CSV/JSON (padrão: data/raw/dialogues)",
    )
    return parser.parse_args()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    args = parse_args()
    collector = DialogueCollector()

    targets: list[Path] = []
    if args.input:
        targets.append(args.input)
    else:
        source_dir = args.input_dir or collector.output_dir
        targets.extend(sorted(source_dir.glob("*.csv")))
        targets.extend(sorted(source_dir.glob("*.json")))

    summary = collector.ingest_paths(targets)
    logger.info("Resumo Diálogos: %s", summary)


if __name__ == "__main__":
    main()
