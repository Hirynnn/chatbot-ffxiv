"""Testes unitários para o coletor da XIVAPI v2 usando transporte HTTP simulado."""

import json
from pathlib import Path

import httpx

from src.collectors.xivapi import SHEET_CONFIGS, XIVAPICollector


def _mock_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        after = request.url.params.get("after")
        if after is None:
            payload = {
                "version": "test-v1",
                "rows": [
                    {"row_id": 0, "fields": {"Name": "", "Abbreviation": ""}},
                    {"row_id": 1, "fields": {"Name": "gladiator", "Abbreviation": "GLA"}},
                ],
            }
        elif after == "1":
            payload = {
                "version": "test-v1",
                "rows": [
                    {"row_id": 2, "fields": {"Name": "pugilist", "Abbreviation": "PGL"}},
                ],
            }
        else:
            payload = {"version": "test-v1", "rows": []}
        return httpx.Response(200, json=payload)

    return httpx.MockTransport(handler)


def test_collect_sheet_paginates_skips_empty_and_resumes(tmp_path: Path) -> None:
    client = httpx.Client(base_url="https://v2.xivapi.com/api", transport=_mock_transport())

    with XIVAPICollector(output_dir=tmp_path, delay_seconds=0, client=client) as collector:
        summary = collector.collect_sheet(SHEET_CONFIGS["ClassJob"], limit=2)
        assert summary["pages_fetched"] == 2
        assert summary["new_rows"] == 2
        assert summary["total_rows"] == 2

        saved = json.loads((tmp_path / "classjob.json").read_text(encoding="utf-8"))
        assert saved["last_row_id"] == 2
        assert "0" not in saved["rows"]
        assert saved["rows"]["1"]["fields"]["Abbreviation"] == "GLA"
        assert saved["rows"]["2"]["fields"]["Abbreviation"] == "PGL"

        # Segunda execução deve retomar de after=2 e não duplicar nem baixar tudo de novo
        summary_second = collector.collect_sheet(SHEET_CONFIGS["ClassJob"], limit=2)
        assert summary_second["new_rows"] == 0
        assert summary_second["total_rows"] == 2
