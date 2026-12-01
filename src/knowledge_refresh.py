"""Agendamento local da reindexação da base de conhecimento."""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.config import get_settings

logger = logging.getLogger(__name__)
REFRESH_INTERVAL = timedelta(days=90)
INDEX_VERSION = 2


class KnowledgeRefresh:
    """Processa e indexa as fontes locais na primeira execução e a cada 90 dias."""

    def __init__(self) -> None:
        settings = get_settings()
        self.state_path = settings.data_processed_dir / "refresh_state.json"
        self._lock = threading.Lock()
        self._status: dict[str, Any] = {"state": "idle", "message": ""}

    def status(self) -> dict[str, Any]:
        saved = self._read_state()
        return {
            **self._status,
            "last_success": saved.get("last_success"),
            "interval_days": REFRESH_INTERVAL.days,
        }

    def is_due(self) -> bool:
        saved = self._read_state()
        if (
            saved.get("embedding_model") != get_settings().embedding_model
            or saved.get("index_version") != INDEX_VERSION
        ):
            return True
        last_success = saved.get("last_success")
        if not last_success:
            return True
        try:
            timestamp = datetime.fromisoformat(last_success)
        except (TypeError, ValueError):
            return True
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) - timestamp >= REFRESH_INTERVAL

    def refresh(self, vector_store: Any, *, force: bool = False) -> dict[str, Any]:
        if not force and not self.is_due():
            self._status = {"state": "current", "message": "A base ainda está atualizada."}
            return self.status()
        if not self._lock.acquire(blocking=False):
            return {**self.status(), "state": "running", "message": "A atualização já está em andamento."}

        self._status = {"state": "running", "message": "Processando e indexando as fontes locais..."}
        try:
            from src.processing.text_processor import TextProcessor

            docs = TextProcessor().process_all()
            if not docs:
                raise RuntimeError("Nenhum documento encontrado em data/raw para indexar.")
            indexed = vector_store.rebuild_documents(docs)
            completed_at = datetime.now(timezone.utc).isoformat()
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            temp_path = self.state_path.with_suffix(".tmp")
            temp_path.write_text(
                json.dumps(
                    {
                        "last_success": completed_at,
                        "indexed_documents": indexed,
                        "embedding_model": get_settings().embedding_model,
                        "index_version": INDEX_VERSION,
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            temp_path.replace(self.state_path)
            self._status = {
                "state": "success",
                "message": f"Base atualizada: {indexed} documentos processados.",
            }
            logger.info(self._status["message"])
        except Exception as exc:
            self._status = {"state": "error", "message": f"Falha ao atualizar a base: {exc}"}
            logger.exception("Falha na atualização da base de conhecimento")
        finally:
            self._lock.release()
        return self.status()

    def _read_state(self) -> dict[str, Any]:
        try:
            return json.loads(self.state_path.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return {}


knowledge_refresh = KnowledgeRefresh()
