"""Configurações centralizadas do projeto FFXIV AI carregadas via .env."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from src.models import Expansion

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Configurações da aplicação carregadas a partir de variáveis de ambiente e .env."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str = Field(default="")
    gemini_model: str = Field(default="gemini-3.8-flash")
    embedding_model: str = Field(default="intfloat/multilingual-e5-small")
    retrieval_max_distance: float = Field(default=0.16, ge=0.0, le=2.0)
    chroma_db_path: Path = Field(default=PROJECT_ROOT / "storage" / "chroma_db")
    default_max_expansion: Expansion = Field(default=Expansion.DT)

    data_raw_dir: Path = Field(default=PROJECT_ROOT / "data" / "raw")
    data_processed_dir: Path = Field(default=PROJECT_ROOT / "data" / "processed")

    @field_validator("default_max_expansion", mode="before")
    @classmethod
    def _parse_expansion(cls, value: str | Expansion) -> Expansion:
        if isinstance(value, Expansion):
            return value
        return Expansion.from_value(value)

    @field_validator("chroma_db_path", "data_raw_dir", "data_processed_dir", mode="before")
    @classmethod
    def _resolve_relative_path(cls, value: str | Path) -> Path:
        path = Path(value)
        if not path.is_absolute():
            return PROJECT_ROOT / path
        return path

    def ensure_directories(self) -> None:
        """Cria os diretórios locais de dados e armazenamento caso não existam."""
        for sub in ("xivapi", "wiki", "dialogues"):
            (self.data_raw_dir / sub).mkdir(parents=True, exist_ok=True)
        for sub in ("quests", "characters", "lore", "dialogues"):
            (self.data_processed_dir / sub).mkdir(parents=True, exist_ok=True)
        self.chroma_db_path.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    """Retorna uma instância única (cacheada) das configurações."""
    return Settings()
