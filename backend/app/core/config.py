from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - optional during early bootstrap
    load_dotenv = None


BACKEND_DIR = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_DIR.parent

if load_dotenv:
    load_dotenv(BACKEND_DIR / ".env")


def _bool_env(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    app_name: str = os.getenv("APP_NAME", "Hinsig Revenue Intelligence")
    app_env: str = os.getenv("APP_ENV", "development")
    cors_origins: tuple[str, ...] = tuple(
        origin.strip()
        for origin in os.getenv("APP_CORS_ORIGINS", "http://localhost:3001,http://127.0.0.1:3001").split(",")
        if origin.strip()
    )
    default_tenant_id: int = _int_env("DEFAULT_TENANT_ID", 1)
    scraper_headless: bool = _bool_env("SCRAPER_HEADLESS", False)
    scraper_default_days: int = _int_env("SCRAPER_DEFAULT_DAYS", 1)
    allow_demo_auth_bypass: bool = _bool_env(
        "ALLOW_DEMO_AUTH_BYPASS",
        os.getenv("APP_ENV", "development").lower() == "development",
    )
    admin_key: str = os.getenv("HINSIG_ADMIN_KEY", "hinsig-admin")
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "qwen3:4b")

    @property
    def legacy_app_path(self) -> str:
        return str(PROJECT_ROOT)

    @property
    def db_config(self) -> dict:
        file_password = ""
        cfg_path = PROJECT_ROOT / "db_config.json"
        if cfg_path.exists():
            try:
                import json

                file_password = json.loads(cfg_path.read_text(encoding="utf-8")).get("password", "")
            except Exception:
                file_password = ""

        return {
            "host": os.getenv("DB_HOST", "localhost"),
            "port": _int_env("DB_PORT", 5432),
            "dbname": os.getenv("DB_NAME", "trivago_bot"),
            "user": os.getenv("DB_USER", "postgres"),
            "password": os.getenv("DB_PASSWORD", file_password),
            "enabled": _bool_env("DB_ENABLED", True),
            "tenant_id": self.default_tenant_id,
        }


settings = Settings()
