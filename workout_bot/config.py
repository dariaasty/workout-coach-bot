from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


@dataclass(frozen=True)
class Settings:
    bot_token: str
    owner_id: int | None
    timezone: str
    database_path: Path
    openai_api_key: str
    openai_model: str


def load_settings() -> Settings:
    project_root = Path(__file__).resolve().parent.parent
    _load_dotenv(project_root / ".env")

    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    owner_id_raw = os.environ.get("TELEGRAM_OWNER_ID", "").strip()
    database_path_raw = os.environ.get("DATABASE_PATH", "data/workout_bot.sqlite3").strip()
    timezone = os.environ.get("BOT_TIMEZONE", "Asia/Almaty").strip()
    openai_api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    openai_model = os.environ.get("OPENAI_MODEL", "gpt-5.1").strip()

    return Settings(
        bot_token=bot_token,
        owner_id=int(owner_id_raw) if owner_id_raw else None,
        timezone=timezone,
        database_path=(project_root / database_path_raw).resolve(),
        openai_api_key=openai_api_key,
        openai_model=openai_model,
    )
