"""Coletor incremental para a XIVAPI v2 (https://v2.xivapi.com).

Uso pela linha de comando:
    python -m src.collectors.xivapi
    python -m src.collectors.xivapi --sheets Quest ClassJob --max-pages 2
"""

from __future__ import annotations

import argparse
import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from src.config import get_settings

logger = logging.getLogger(__name__)

BASE_URL = "https://v2.xivapi.com/api"
DEFAULT_USER_AGENT = "FFXIV-AI-Collector/0.1 (Educational/Portfolio Project)"


@dataclass(frozen=True)
class SheetSpec:
    """Configuração de coleta para uma planilha da XIVAPI v2."""

    name: str
    fields: str
    non_empty_field: str


SHEET_CONFIGS: dict[str, SheetSpec] = {
    "Quest": SheetSpec(
        name="Quest",
        fields="Name,Id,Expansion.Name,PlaceName.Name,JournalGenre.Name",
        non_empty_field="Name",
    ),
    "ENpcResident": SheetSpec(
        name="ENpcResident",
        fields="Singular,Title",
        non_empty_field="Singular",
    ),
    "ClassJob": SheetSpec(
        name="ClassJob",
        fields="Name,Abbreviation,StartingLevel",
        non_empty_field="Name",
    ),
    "Action": SheetSpec(
        name="Action",
        fields="Name,ClassJob.Name,ClassJobLevel",
        non_empty_field="Name",
    ),
    "Item": SheetSpec(
        name="Item",
        fields="Name,Description,ItemUICategory.Name",
        non_empty_field="Name",
    ),
}


class XIVAPICollector:
    """Cliente paginado e incremental para planilhas da XIVAPI v2."""

    def __init__(
        self,
        output_dir: Path | None = None,
        language: str = "en",
        delay_seconds: float = 0.15,
        client: httpx.Client | None = None,
    ) -> None:
        settings = get_settings()
        self.output_dir = output_dir or (settings.data_raw_dir / "xivapi")
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.language = language
        self.delay_seconds = delay_seconds
        self._owns_client = client is None
        self.client = client or httpx.Client(
            base_url=BASE_URL,
            timeout=30.0,
            headers={"User-Agent": DEFAULT_USER_AGENT},
        )

    def close(self) -> None:
        """Fecha o cliente HTTP caso tenha sido criado internamente."""
        if self._owns_client:
            self.client.close()

    def __enter__(self) -> "XIVAPICollector":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    @retry(
        retry=retry_if_exception_type((httpx.RequestError, httpx.HTTPStatusError)),
        stop=stop_after_attempt(4),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        reraise=True,
    )
    def fetch_page(
        self,
        sheet: str,
        fields: str,
        limit: int = 100,
        after: int | None = None,
    ) -> dict[str, Any]:
        """Busca uma página de registros de uma planilha da XIVAPI v2."""
        params: dict[str, Any] = {
            "limit": limit,
            "fields": fields,
            "language": self.language,
        }
        if after is not None:
            params["after"] = after

        response = self.client.get(f"/sheet/{sheet}", params=params)
        if response.status_code == 429 or response.status_code >= 500:
            response.raise_for_status()
        response.raise_for_status()
        return response.json()

    def _sheet_path(self, sheet: str) -> Path:
        return self.output_dir / f"{sheet.lower()}.json"

    def _load_existing(self, sheet: str) -> dict[str, Any]:
        path = self._sheet_path(sheet)
        if not path.exists():
            return {"sheet": sheet, "version": None, "last_row_id": None, "rows": {}}

        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        if "rows" not in data or not isinstance(data["rows"], dict):
            data["rows"] = {}
        return data

    def _save_atomic(self, sheet: str, payload: dict[str, Any]) -> Path:
        path = self._sheet_path(sheet)
        tmp_path = path.with_suffix(".json.tmp")
        with tmp_path.open("w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        tmp_path.replace(path)
        return path

    def collect_sheet(
        self,
        spec: SheetSpec,
        limit: int = 100,
        max_pages: int | None = None,
        full_refresh: bool = False,
    ) -> dict[str, Any]:
        """Coleta uma planilha de forma paginada e incremental."""
        existing = (
            {"sheet": spec.name, "version": None, "last_row_id": None, "rows": {}}
            if full_refresh
            else self._load_existing(spec.name)
        )
        rows_by_id: dict[str, Any] = existing["rows"]
        after: int | None = existing.get("last_row_id")
        version: str | None = existing.get("version")

        pages_fetched = 0
        new_rows_count = 0

        logger.info(
            "Iniciando coleta de '%s' (registros existentes: %d, cursor after=%s)",
            spec.name,
            len(rows_by_id),
            after,
        )

        while max_pages is None or pages_fetched < max_pages:
            data = self.fetch_page(spec.name, spec.fields, limit=limit, after=after)
            version = data.get("version", version)
            batch = data.get("rows", [])
            pages_fetched += 1

            if not batch:
                logger.info("Fim da planilha '%s' na página %d.", spec.name, pages_fetched)
                break

            for row in batch:
                row_id = row["row_id"]
                after = row_id
                fields = row.get("fields", {})
                primary_val = str(fields.get(spec.non_empty_field, "") or "").strip()
                if not primary_val:
                    continue

                key = str(row_id)
                if key not in rows_by_id:
                    new_rows_count += 1
                rows_by_id[key] = row

            existing["version"] = version
            existing["last_row_id"] = after
            existing["rows"] = rows_by_id
            self._save_atomic(spec.name, existing)

            logger.info(
                "[%s] Página %d processada | total salvo: %d (+%d novos) | último row_id: %s",
                spec.name,
                pages_fetched,
                len(rows_by_id),
                new_rows_count,
                after,
            )

            if len(batch) < limit:
                break

            if self.delay_seconds > 0:
                time.sleep(self.delay_seconds)

        return {
            "sheet": spec.name,
            "pages_fetched": pages_fetched,
            "new_rows": new_rows_count,
            "total_rows": len(rows_by_id),
            "output_file": str(self._sheet_path(spec.name)),
        }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Coletor incremental da XIVAPI v2")
    parser.add_argument(
        "--sheets",
        nargs="+",
        choices=list(SHEET_CONFIGS.keys()),
        default=list(SHEET_CONFIGS.keys()),
        help="Planilhas a coletar (padrão: todas configuradas)",
    )
    parser.add_argument("--limit", type=int, default=100, help="Registros por página")
    parser.add_argument("--max-pages", type=int, default=None, help="Limite opcional de páginas")
    parser.add_argument(
        "--full",
        action="store_true",
        help="Ignora o cursor anterior e recoleta desde o início",
    )
    return parser.parse_args()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    args = parse_args()

    with XIVAPICollector() as collector:
        for sheet_name in args.sheets:
            spec = SHEET_CONFIGS[sheet_name]
            try:
                summary = collector.collect_sheet(
                    spec,
                    limit=args.limit,
                    max_pages=args.max_pages,
                    full_refresh=args.full,
                )
                logger.info("Resumo %s: %s", sheet_name, summary)
            except Exception as exc:
                logger.error("Erro ao coletar '%s': %s", sheet_name, exc, exc_info=True)


if __name__ == "__main__":
    main()
