from pathlib import Path
import secrets
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env", extra="ignore"
    )
    openrouter_api_key: str = ""
    openrouter_model: str = "openai/gpt-4.1-mini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-live"
    gemini_thinking_level: str = "MINIMAL"
    jwt_secret: str = Field(default_factory=lambda: secrets.token_urlsafe(48), min_length=32)
    internal_secret: str = Field(default_factory=lambda: secrets.token_urlsafe(48), min_length=32)
    internal_base_url: str = "http://127.0.0.1:8000"
    db_path: str = "meridian.sqlite"
    origins: list[str] = [
        f"http://{host}:{port}" for host in ("localhost", "127.0.0.1") for port in (5173, 8000, 8080)
    ]
    allow_operator: bool = True
    demo_mode: bool = True
    preview_limits: bool = False


settings = Settings()
