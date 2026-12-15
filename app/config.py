import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass
class Settings:
    hotel_config: Path = ROOT / "config" / "hotel.toml"
    database: str = str(ROOT / "data" / "chatbot.db")
    ai_enabled: bool = True
    claude_model: str = "claude-opus-5-5"
    claude_effort: str = "low"
    admin_token: str = ""
    cors_origins: list[str] = field(default_factory=list)
    chat_rate_per_minute: int = 20
    whatsapp_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_verify_token: str = ""
    whatsapp_app_secret: str = ""
    whatsapp_api_version: str = "v23.0"
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    @property
    def whatsapp_enabled(self) -> bool:
        return bool(self.whatsapp_token and self.whatsapp_phone_number_id
                    and self.whatsapp_verify_token and self.whatsapp_app_secret)

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            hotel_config=Path(_env("HOTEL_CONFIG") or ROOT / "config" / "hotel.toml"),
            database=_env("DATABASE_PATH") or str(ROOT / "data" / "chatbot.db"),
            # the Anthropic SDK reads ANTHROPIC_API_KEY itself; without it we use rules
            ai_enabled=bool(_env("ANTHROPIC_API_KEY")) and _env("AI_ENABLED", "1") != "0",
            claude_model=_env("CLAUDE_MODEL", "claude-opus-5-5"),
            claude_effort=_env("CLAUDE_EFFORT", "low"),
            admin_token=_env("ADMIN_TOKEN"),
            cors_origins=[o.strip() for o in _env("CORS_ORIGINS").split(",") if o.strip()],
            chat_rate_per_minute=int(_env("CHAT_RATE_PER_MINUTE", "20")),
            whatsapp_token=_env("WHATSAPP_TOKEN"),
            whatsapp_phone_number_id=_env("WHATSAPP_PHONE_NUMBER_ID"),
            whatsapp_verify_token=_env("WHATSAPP_VERIFY_TOKEN"),
            whatsapp_app_secret=_env("WHATSAPP_APP_SECRET"),
            whatsapp_api_version=_env("WHATSAPP_API_VERSION", "v23.0"),
            telegram_bot_token=_env("TELEGRAM_BOT_TOKEN"),
            telegram_chat_id=_env("TELEGRAM_CHAT_ID"),
        )
