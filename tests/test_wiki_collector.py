"""Testes unitários para o coletor da Gamer Escape Wiki."""

import json
from pathlib import Path

import httpx

from src.collectors.wiki import WikiCollector


def _mock_wiki_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        action = request.url.params.get("action")
        list_param = request.url.params.get("list")
        titles = request.url.params.get("titles")

        if action == "query" and list_param == "search":
            return httpx.Response(
                200,
                json={"query": {"search": [{"title": "Emet-Selch"}, {"title": "Amaurot"}]}},
            )

        if action == "query" and titles == "Emet-Selch":
            return httpx.Response(
                200,
                json={
                    "query": {
                        "pages": [
                            {
                                "pageid": 12345,
                                "title": "Emet-Selch",
                                "fullurl": "https://ffxiv.gamerescape.com/wiki/Emet-Selch",
                                "categories": [{"title": "Category:Shadowbringers"}],
                                "revisions": [
                                    {
                                        "timestamp": "2024-01-01T00:00:00Z",
                                        "slots": {
                                            "main": {
                                                "content": "'''Emet-Selch''' is an [[Ascian]]."
                                            }
                                        },
                                    }
                                ],
                            }
                        ]
                    }
                },
            )

        return httpx.Response(200, json={"query": {"pages": [{"missing": True, "title": titles}]}})

    return httpx.MockTransport(handler)


def test_wiki_collector_search_and_incremental_save(tmp_path: Path) -> None:
    client = httpx.Client(transport=_mock_wiki_transport())
    with WikiCollector(output_dir=tmp_path, delay_seconds=0, client=client) as collector:
        found = collector.search_titles("Emet-Selch", limit=2)
        assert found == ["Emet-Selch", "Amaurot"]

        summary = collector.collect_titles(["Emet-Selch", "MissingPage"])
        assert summary["collected"] == 1
        assert summary["total_saved"] == 1

        saved = json.loads((tmp_path / "pages.json").read_text(encoding="utf-8"))
        assert "Emet-Selch" in saved["pages"]
        assert saved["pages"]["Emet-Selch"]["categories"] == ["Shadowbringers"]

        # Segunda coleta sem refresh deve pular página já salva
        summary2 = collector.collect_titles(["Emet-Selch"])
        assert summary2["skipped"] == 1
        assert summary2["collected"] == 0
