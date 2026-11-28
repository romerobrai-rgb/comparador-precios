"""Configuración centralizada, leída desde variables de entorno (.env)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _load_dotenv(path: Path) -> None:
    """Carga un .env simple (KEY=VALUE) sin dependencias externas."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(Path(__file__).resolve().parent.parent / ".env")


def _csv(value: str) -> list[str]:
    return [v.strip().lstrip("+") for v in value.split(",") if v.strip()]


@dataclass(frozen=True)
class Settings:
    # WhatsApp Cloud API (Meta)
    whatsapp_token: str = os.getenv("WHATSAPP_TOKEN", "")
    whatsapp_phone_number_id: str = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
    whatsapp_verify_token: str = os.getenv("WHATSAPP_VERIFY_TOKEN", "cambiame")
    whatsapp_app_secret: str = os.getenv("WHATSAPP_APP_SECRET", "")
    graph_api_version: str = os.getenv("GRAPH_API_VERSION", "v21.0")

    # En Argentina WhatsApp entrega los números como 549XXXXXXXXXX pero en modo de
    # prueba Meta a veces exige enviar a 54XXXXXXXXXX. Activalo si ves el error 131030.
    fix_argentina_numbers: bool = os.getenv("FIX_ARGENTINA_NUMBERS", "false").lower() in ("1", "true", "yes")

    # Seguridad: números autorizados (vacío = cualquiera puede usar el bot)
    allowed_numbers: list[str] = field(
        default_factory=lambda: _csv(os.getenv("ALLOWED_NUMBERS", ""))
    )

    # Telegram (más simple: creá el bot con @BotFather y pegá el token)
    telegram_token: str = os.getenv("TELEGRAM_TOKEN", "")
    telegram_allowed_ids: list[str] = field(
        default_factory=lambda: _csv(os.getenv("TELEGRAM_ALLOWED_IDS", ""))
    )

    # Base de datos (SQLite por defecto; acepta PostgreSQL)
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./finanzas.db")

    # Preferencias
    default_currency: str = os.getenv("DEFAULT_CURRENCY", "ARS")
    timezone: str = os.getenv("TIMEZONE", "America/Argentina/Buenos_Aires")


settings = Settings()
