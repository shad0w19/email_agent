from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


APP_DIR = Path(__file__).resolve().parent
BACKEND_DIR = APP_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore")

    groq_api_key: str = Field(alias="GROQ_API_KEY")
    groq_model: str = Field(default="llama-3.3-70b-versatile", alias="GROQ_MODEL")
    gmail_credentials_path: Path = Field(default=Path("credentials.json"), alias="GMAIL_CREDENTIALS_PATH")
    gmail_token_path: Path = Field(default=Path("token.json"), alias="GMAIL_TOKEN_PATH")
    gmail_scopes: str = Field(
        default="https://www.googleapis.com/auth/gmail.modify,https://www.googleapis.com/auth/gmail.compose",
        alias="GMAIL_SCOPES",
    )
    request_timeout_seconds: int = Field(default=30, alias="REQUEST_TIMEOUT_SECONDS")

    @property
    def parsed_gmail_scopes(self) -> list[str]:
        return [item.strip() for item in self.gmail_scopes.split(",") if item.strip()]

    @property
    def resolved_gmail_credentials_path(self) -> Path:
        return self._resolve_path(self.gmail_credentials_path)

    @property
    def resolved_gmail_token_path(self) -> Path:
        return self._resolve_path(self.gmail_token_path)

    @staticmethod
    def _resolve_path(value: Path) -> Path:
        return value if value.is_absolute() else BACKEND_DIR / value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
