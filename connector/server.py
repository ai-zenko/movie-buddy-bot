"""TMDB connector (remote MCP server) for Claude / Claude Duet.

Claude calls these tools itself; your Claude subscription covers the model, so no
Claude API key is needed. Deploy it anywhere with HTTPS (see README) and add
https://<host>/<CONNECTOR_TOKEN> as a custom connector in Claude.

The secret token in the URL is the only guard: anyone with the full URL can use
your TMDB key, so do not share it.
"""

import json
import logging
import os

import httpx
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from bot.tmdb import TMDB

# httpx logs full request URLs, which would put the TMDB key into the server logs.
logging.getLogger("httpx").setLevel(logging.WARNING)

INSTRUCTIONS = """\
Дані про фільми й серіали з TMDB: пошук, деталі (творці, актори, жанри, ключові слова,
тривалість, сезони, статус серіалу, наступна серія), де легально дивитись у регіоні,
рекомендації TMDB, підбір за фільтрами і тренди. Перевіряй тут кожен тайтл перед тим,
як порадити, щоб не порадити неіснуючий, і бери звідси рік, кількість сезонів і де
дивитись. Для серіалів next_episode_to_air показує, коли вийде нова серія чи сезон.
"""

mcp = MCPServer(name="TMDB Movies", instructions=INSTRUCTIONS)
_tmdb: TMDB | None = None


def tmdb() -> TMDB:
    global _tmdb
    if _tmdb is None:
        key = os.environ.get("TMDB_API_KEY", "").strip()
        if not key:
            raise RuntimeError("TMDB_API_KEY не задано на сервері")
        _tmdb = TMDB(key, os.environ.get("WATCH_REGION", "UA"))
    return _tmdb


async def _call(coro) -> str:
    try:
        return json.dumps(await coro, ensure_ascii=False)
    except httpx.HTTPStatusError as e:
        return f"Помилка TMDB: HTTP {e.response.status_code}"
    except httpx.HTTPError as e:
        return f"TMDB недоступний: {type(e).__name__}"
    except ValueError as e:
        return f"Помилка: {e}"


@mcp.tool()
async def search_titles(query: str, kind: str = "any", year: int | None = None) -> str:
    """Пошук фільмів і серіалів за назвою (будь-якою мовою).

    kind: "movie" (фільм), "tv" (серіал) або "any". year: рік виходу, якщо відомий.
    Повертає tmdb_id, назву, оригінальну назву, рік, рейтинг і короткий опис.
    """
    if kind not in ("movie", "tv", "any"):
        return "Помилка: kind має бути movie, tv або any"
    return await _call(tmdb().search(query, kind, year))


@mcp.tool()
async def get_title_details(tmdb_id: int, kind: str) -> str:
    """Повна інформація про фільм (kind="movie") чи серіал (kind="tv") за tmdb_id.

    Жанри, режисер або творці, сценаристи, актори, ключові слова, тривалість або сезони,
    статус серіалу (Ended / Returning Series), остання і наступна серія, рейтинг,
    де дивитись у регіоні користувача і схожі тайтли за версією TMDB.
    """
    if kind not in ("movie", "tv"):
        return "Помилка: kind має бути movie або tv"
    return await _call(tmdb().details(tmdb_id, kind))


@mcp.tool()
async def discover_titles(
    kind: str,
    genres: list[str] | None = None,
    exclude_genres: list[str] | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    min_rating: float | None = None,
    min_votes: int | None = 200,
    original_language: str | None = None,
    sort_by: str = "vote_average.desc",
    page: int = 1,
) -> str:
    """Підбір фільмів (kind="movie") або серіалів (kind="tv") за фільтрами.

    genres / exclude_genres: назви жанрів TMDB українською чи англійською
    (напр. "драма", "Crime", "Sci-Fi & Fantasy" для серіалів). original_language: ISO 639-1
    ("en", "ko", "uk"). sort_by: "vote_average.desc" або "popularity.desc".
    """
    if kind not in ("movie", "tv"):
        return "Помилка: kind має бути movie або tv"
    if sort_by not in ("vote_average.desc", "popularity.desc"):
        return "Помилка: sort_by має бути vote_average.desc або popularity.desc"
    return await _call(tmdb().discover(
        kind, genres, exclude_genres, year_from, year_to, min_rating, min_votes,
        original_language, sort_by, page,
    ))


@mcp.tool()
async def get_trending(kind: str = "all", window: str = "week") -> str:
    """Що зараз популярне. kind: "all", "movie" або "tv"; window: "day" або "week"."""
    if kind not in ("all", "movie", "tv") or window not in ("day", "week"):
        return "Помилка: kind — all/movie/tv, window — day/week"
    return await _call(tmdb().trending(kind, window))


def create_app():
    token = os.environ.get("CONNECTOR_TOKEN", "").strip()
    if len(token) < 16:
        raise RuntimeError("Задай CONNECTOR_TOKEN: випадковий рядок щонайменше з 16 символів")
    return mcp.streamable_http_app(
        streamable_http_path=f"/{token}",
        stateless_http=True,
        json_response=True,
        # Behind a hosting proxy the Host header is the public domain; the secret path guards access.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
        host="0.0.0.0",
    )
