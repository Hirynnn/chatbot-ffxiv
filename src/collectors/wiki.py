"""Coletor incremental para a FFXIV Gamer Escape Wiki via MediaWiki Action API.

Uso pela linha de comando:
    python -m src.collectors.wiki --titles "Emet-Selch" "Hydaelyn" "Zodiark"
    python -m src.collectors.wiki --search "Amaurot" --limit 5
"""

from __future__ import annotations

import argparse
import json
import logging
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from src.config import get_settings

logger = logging.getLogger(__name__)

WIKI_API_URL = "https://ffxiv.consolegameswiki.com/mediawiki/api.php"
WIKI_BASE_PAGE_URL = "https://ffxiv.consolegameswiki.com/wiki/"
DEFAULT_USER_AGENT = "FFXIV-AI-Collector/0.1 (Educational/Portfolio Project; MediaWiki API)"


class WikiCollector:
    """Cliente para a API oficial do MediaWiki da Gamer Escape."""

    def __init__(
        self,
        output_dir: Path | None = None,
        delay_seconds: float = 0.5,
        client: httpx.Client | None = None,
    ) -> None:
        settings = get_settings()
        self.output_dir = output_dir or (settings.data_raw_dir / "wiki")
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.delay_seconds = delay_seconds
        self._owns_client = client is None
        self.client = client or httpx.Client(
            timeout=30.0,
            headers={"User-Agent": DEFAULT_USER_AGENT},
            follow_redirects=True,
        )

    def close(self) -> None:
        """Fecha o cliente HTTP interno."""
        if self._owns_client:
            self.client.close()

    def __enter__(self) -> "WikiCollector":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    @property
    def storage_path(self) -> Path:
        return self.output_dir / "pages.json"

    def _load_existing(self) -> dict[str, Any]:
        if not self.storage_path.exists():
            return {"source": "gamerescape_wiki", "pages": {}}
        with self.storage_path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        if "pages" not in data or not isinstance(data["pages"], dict):
            data["pages"] = {}
        return data

    def _save_atomic(self, payload: dict[str, Any]) -> Path:
        tmp_path = self.storage_path.with_suffix(".json.tmp")
        with tmp_path.open("w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        tmp_path.replace(self.storage_path)
        return self.storage_path

    @retry(
        retry=retry_if_exception_type((httpx.RequestError, httpx.HTTPStatusError)),
        stop=stop_after_attempt(4),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        reraise=True,
    )
    def _api_get(self, params: dict[str, Any]) -> dict[str, Any]:
        query_params = {"format": "json", "formatversion": "2", **params}
        response = self.client.get(WIKI_API_URL, params=query_params)
        if response.status_code == 429 or response.status_code >= 500:
            response.raise_for_status()
        response.raise_for_status()
        return response.json()

    def search_titles(self, query: str, limit: int = 10) -> list[str]:
        """Busca títulos de artigos na Wiki usando action=query&list=search."""
        data = self._api_get(
            {
                "action": "query",
                "list": "search",
                "srsearch": query,
                "srlimit": limit,
            }
        )
        results = data.get("query", {}).get("search", [])
        return [item["title"] for item in results if "title" in item]

    def fetch_category_titles(self, category: str, limit: int = 50) -> list[str]:
        """Lista títulos pertencentes a uma categoria da Wiki."""
        cat_name = category if category.startswith("Category:") else f"Category:{category}"
        titles: list[str] = []
        cmcontinue: str | None = None

        while len(titles) < limit:
            params: dict[str, Any] = {
                "action": "query",
                "list": "categorymembers",
                "cmtitle": cat_name,
                "cmlimit": min(50, limit - len(titles)),
            }
            if cmcontinue:
                params["cmcontinue"] = cmcontinue

            data = self._api_get(params)
            members = data.get("query", {}).get("categorymembers", [])
            for member in members:
                if member.get("ns", 0) == 0 and "title" in member:
                    titles.append(member["title"])

            cmcontinue = data.get("continue", {}).get("cmcontinue")
            if not cmcontinue:
                break
            if self.delay_seconds > 0:
                time.sleep(self.delay_seconds)

        return titles[:limit]

    def fetch_page(self, title: str) -> dict[str, Any] | None:
        """Obtém wikitexto, categorias e URL canônica de uma página da Wiki."""
        data = self._api_get(
            {
                "action": "query",
                "titles": title,
                "prop": "revisions|categories|info",
                "rvprop": "content|timestamp",
                "rvslots": "main",
                "inprop": "url",
                "cllimit": "max",
                "redirects": "1",
            }
        )
        pages = data.get("query", {}).get("pages", [])
        if not pages:
            return None

        page = pages[0]
        if page.get("missing"):
            logger.warning("Página não encontrada na Wiki: '%s'", title)
            return None

        revisions = page.get("revisions", [])
        content = ""
        timestamp = None
        if revisions:
            rev = revisions[0]
            timestamp = rev.get("timestamp")
            slots = rev.get("slots", {})
            if "main" in slots:
                content = slots["main"].get("content", "")
            else:
                content = rev.get("content", "")

        categories = [
            cat.get("title", "").removeprefix("Category:")
            for cat in page.get("categories", [])
            if cat.get("title")
        ]
        canonical_title = page.get("title", title)
        url = page.get("fullurl") or f"{WIKI_BASE_PAGE_URL}{quote(canonical_title.replace(' ', '_'))}"

        return {
            "pageid": page.get("pageid"),
            "title": canonical_title,
            "url": url,
            "timestamp": timestamp,
            "categories": categories,
            "wikitext": content,
        }

    def collect_titles(self, titles: list[str], refresh: bool = False) -> dict[str, Any]:
        """Coleta uma lista de artigos incrementalmente, evitando duplicações."""
        existing = self._load_existing()
        pages_map: dict[str, Any] = existing["pages"]

        collected_now = 0
        skipped = 0
        errors = 0

        for title in titles:
            if not refresh and title in pages_map:
                skipped += 1
                continue

            try:
                page_data = self.fetch_page(title)
                if page_data:
                    pages_map[page_data["title"]] = page_data
                    collected_now += 1
                    existing["pages"] = pages_map
                    self._save_atomic(existing)
                    logger.info("[Wiki] Coletada: %s", page_data["title"])
            except Exception as exc:
                errors += 1
                logger.error("[Wiki] Erro ao coletar '%s': %s", title, exc)

            if self.delay_seconds > 0:
                time.sleep(self.delay_seconds)

        return {
            "collected": collected_now,
            "skipped": skipped,
            "errors": errors,
            "total_saved": len(pages_map),
            "output_file": str(self.storage_path),
        }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Coletor MediaWiki da Gamer Escape (FFXIV)")
    parser.add_argument("--titles", nargs="+", default=[], help="Títulos exatos de páginas")
    parser.add_argument("--search", type=str, default=None, help="Termo de busca na Wiki")
    parser.add_argument("--category", type=str, default=None, help="Categoria da Wiki para coletar")
    parser.add_argument("--limit", type=int, default=10, help="Limite de títulos em busca/categoria")
    parser.add_argument("--refresh", action="store_true", help="Rebaixa páginas já salvas")
    return parser.parse_args()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    args = parse_args()

    with WikiCollector() as collector:
        titles = list(args.titles)
        if args.search:
            titles.extend(collector.search_titles(args.search, limit=args.limit))
        if args.category:
            titles.extend(collector.fetch_category_titles(args.category, limit=args.limit))

        if not titles:
            logger.info("Nenhum título informado. Use --titles, --search ou --category.")
            return

        unique_titles = list(dict.fromkeys(titles))
        summary = collector.collect_titles(unique_titles, refresh=args.refresh)
        logger.info("Resumo Wiki: %s", summary)


if __name__ == "__main__":
    main()
