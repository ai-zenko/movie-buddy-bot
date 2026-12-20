import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    telegram_token: str
    tmdb_key: str | None
    allowed_user_ids: frozenset[int]
    model: str
    effort: str
    watch_region: str
    db_path: str


def load_config() -> Config:
    load_dotenv()

    def required(name: str) -> str:
        value = os.getenv(name, "").strip()
        if not value:
            raise SystemExit(f"Не задано {name}. Скопіюй .env.example у .env і заповни.")
        return value

    allowed = {
        int(x) for x in os.getenv("ALLOWED_USER_IDS", "").replace(" ", "").split(",") if x
    }
    if not allowed:
        raise SystemExit(
            "Не задано ALLOWED_USER_IDS: без нього ботом (і твоїм ключем Claude) "
            "міг би користуватись будь-хто."
        )
    # The Anthropic client reads ANTHROPIC_API_KEY itself; check it early for a clear error.
    required("ANTHROPIC_API_KEY")

    return Config(
        telegram_token=required("TELEGRAM_BOT_TOKEN"),
        tmdb_key=os.getenv("TMDB_API_KEY", "").strip() or None,
        allowed_user_ids=frozenset(allowed),
        model=os.getenv("CLAUDE_MODEL", "claude-opus-5-5"),
        effort=os.getenv("CLAUDE_EFFORT", "medium"),
        watch_region=os.getenv("WATCH_REGION", "UA"),
        db_path=os.getenv("DB_PATH", "movie_buddy.db"),
    )
