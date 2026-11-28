"""Cliente para a API do Google Gemini usando o SDK oficial google-genai."""

from __future__ import annotations

import logging

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from src.chatbot.prompts import SYSTEM_INSTRUCTION
from src.config import get_settings

logger = logging.getLogger(__name__)

FALLBACK_MODELS: tuple[str, ...] = (
    "gemini-3.8-flash",
    "gemini-3.7-flash",
    "gemini-3.5-flash",
)


class GeminiConfigError(RuntimeError):
    """Erro lançado quando a chave da API do Gemini não está configurada."""


class GeminiClient:
    """Wrapper sobre o SDK google-genai com fallback automático entre modelos gratuitos."""

    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        settings = get_settings()
        raw_key = api_key if api_key is not None else settings.gemini_api_key
        self.api_key = raw_key.strip().strip('"').strip("'")
        self.model = model or settings.gemini_model
        self._client: genai.Client | None = None

    def _get_client(self) -> genai.Client:
        if not self.api_key or self.api_key == "sua_chave_aqui":
            raise GeminiConfigError(
                "GEMINI_API_KEY não configurada. Adicione sua chave gratuita do Google AI Studio "
                "no arquivo .env antes de consultar o modelo."
            )
        if self._client is None:
            self._client = genai.Client(api_key=self.api_key)
        return self._client

    def _candidate_models(self) -> list[str]:
        candidates = [self.model]
        for fallback in FALLBACK_MODELS:
            if fallback not in candidates:
                candidates.append(fallback)
        return candidates

    def generate(self, prompt: str, temperature: float = 0.2) -> str:
        """Envia o prompt ao Gemini e alterna para outro modelo em erros recuperáveis."""
        client = self._get_client()
        last_error: Exception | None = None

        for candidate in self._candidate_models():
            try:
                response = client.models.generate_content(
                    model=candidate,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=SYSTEM_INSTRUCTION,
                        temperature=temperature,
                    ),
                )
                return (response.text or "").strip()
            except genai_errors.APIError as exc:
                last_error = exc
                if exc.code in (404, 429, 503):
                    logger.warning(
                        "Modelo '%s' indisponível (%s). Tentando próximo modelo...",
                        candidate,
                        exc.code,
                    )
                    continue
                raise

        if last_error is not None:
            raise last_error
        raise RuntimeError("Nenhum modelo Gemini disponível respondeu.")
