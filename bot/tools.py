"""Tool definitions for Claude and their implementations."""

import json

import httpx

from .db import STATUSES, Store
from .tmdb import TMDB

KIND = {"type": "string", "enum": ["movie", "tv"], "description": "movie — фільм, tv — серіал"}

TOOLS = [
    {
        "name": "search_titles",
        "description": "Пошук фільмів і серіалів у TMDB за назвою (будь-якою мовою). "
                       "Використовуй, щоб знайти tmdb_id тайтлу, який назвав користувач, "
                       "або щоб перевірити, що тайтл, який ти хочеш порадити, справді існує.",
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "kind": {"type": "string", "enum": ["movie", "tv", "any"]},
                "year": {"type": "integer", "description": "Рік виходу, якщо відомий"},
            },
            "required": ["query"],
        },
    },
    {
        "name": "get_title_details",
        "description": "Повна інформація про тайтл: жанри, режисер/творці, сценаристи, актори, "
                       "ключові слова, тривалість або сезони і статус серіалу, рейтинг, "
                       "де легально дивитись у регіоні користувача, і схожі тайтли від TMDB.",
        "input_schema": {
            "type": "object",
            "properties": {"tmdb_id": {"type": "integer"}, "kind": KIND},
            "required": ["tmdb_id", "kind"],
        },
    },
    {
        "name": "discover_titles",
        "description": "Підбір тайтлів за фільтрами (жанри, роки, рейтинг, мова оригіналу). "
                       "Жанри — назви українською або англійською, як у TMDB "
                       "(напр. 'драма', 'Science Fiction', 'Sci-Fi & Fantasy' для серіалів).",
        "input_schema": {
            "type": "object",
            "properties": {
                "kind": KIND,
                "genres": {"type": "array", "items": {"type": "string"}},
                "exclude_genres": {"type": "array", "items": {"type": "string"}},
                "year_from": {"type": "integer"},
                "year_to": {"type": "integer"},
                "min_rating": {"type": "number"},
                "min_votes": {"type": "integer", "description": "Мінімум голосів, за замовчуванням 200"},
                "original_language": {"type": "string", "description": "ISO 639-1, напр. 'ko', 'en', 'uk'"},
                "sort_by": {"type": "string", "enum": ["vote_average.desc", "popularity.desc"]},
                "page": {"type": "integer"},
            },
            "required": ["kind"],
        },
    },
    {
        "name": "get_trending",
        "description": "Що зараз популярне (за день або тиждень). Для запитів на кшталт «що нового».",
        "input_schema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["all", "movie", "tv"]},
                "window": {"type": "string", "enum": ["day", "week"]},
            },
        },
    },
    {
        "name": "save_title",
        "description": "Запам'ятати ставлення користувача до тайтлу. Викликай щоразу, коли "
                       "користувач каже, що щось бачив, що йому сподобалось/не сподобалось, "
                       "що хоче подивитись, або що порада йому не цікава. Якщо є search_titles, "
                       "спершу знайди tmdb_id; без TMDB передай tmdb_id = 0.",
        "input_schema": {
            "type": "object",
            "properties": {
                "tmdb_id": {"type": "integer"},
                "kind": KIND,
                "title": {"type": "string"},
                "year": {"type": "integer"},
                "status": {
                    "type": "string", "enum": list(STATUSES),
                    "description": "loved — у захваті; liked — сподобалось; ok — нормально; "
                                   "disliked — не сподобалось; not_interested — не радити; "
                                   "want_to_watch — хоче подивитись",
                },
                "rating": {"type": "integer", "minimum": 1, "maximum": 10},
                "note": {"type": "string", "description": "Чому сподобалось чи ні, своїми словами користувача"},
            },
            "required": ["tmdb_id", "kind", "title", "status"],
        },
    },
    {
        "name": "remove_title",
        "description": "Прибрати тайтл з профілю (якщо користувач каже, що це помилка).",
        "input_schema": {
            "type": "object",
            "properties": {"tmdb_id": {"type": "integer"}, "kind": KIND},
            "required": ["tmdb_id", "kind"],
        },
    },
    {
        "name": "save_preference",
        "description": "Запам'ятати загальне вподобання чи обставину: улюблені/нелюбимі жанри, "
                       "режисери, атмосфера, на яких сервісах є підписка, з ким зазвичай дивиться, "
                       "чи терпить субтитри тощо. Одне коротке твердження за раз.",
        "input_schema": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
    },
    {
        "name": "remove_preference",
        "description": "Видалити застаріле вподобання за його id з профілю ([pref N]).",
        "input_schema": {
            "type": "object",
            "properties": {"pref_id": {"type": "integer"}},
            "required": ["pref_id"],
        },
    },
    {
        "name": "get_profile",
        "description": "Актуальний профіль користувача: що бачив і як оцінив, вподобання, список «хочу подивитись».",
        "input_schema": {"type": "object", "properties": {}},
    },
]

TMDB_TOOLS = {"search_titles", "get_title_details", "discover_titles", "get_trending"}

# Anthropic-hosted web search: fresh info (new releases, reviews, Ukrainian services).
WEB_SEARCH = {"type": "web_search_20260318", "name": "web_search", "max_uses": 5}


def tools_for(tmdb_enabled: bool) -> list[dict]:
    tools = [t for t in TOOLS if tmdb_enabled or t["name"] not in TMDB_TOOLS]
    return tools + [WEB_SEARCH]


_REQUIRED = {t["name"]: t["input_schema"].get("required", []) for t in TOOLS}


class ToolError(Exception):
    pass


async def run_tool(name: str, args: dict, *, user_id: int, store: Store, tmdb: TMDB | None) -> str:
    """Run one tool call and return its result as text (JSON or a short message)."""
    if name not in _REQUIRED:
        raise ToolError(f"Невідомий інструмент: {name}")
    if not isinstance(args, dict):
        raise ToolError("Аргументи мають бути об'єктом")
    missing = [k for k in _REQUIRED[name] if k not in args]
    if missing:
        raise ToolError(f"Бракує полів: {', '.join(missing)}")
    if name in TMDB_TOOLS and tmdb is None:
        raise ToolError("TMDB не підключено, користуйся web_search")

    try:
        if name == "search_titles":
            result = await tmdb.search(args["query"], args.get("kind", "any"), args.get("year"))
        elif name == "get_title_details":
            result = await tmdb.details(int(args["tmdb_id"]), args["kind"])
        elif name == "discover_titles":
            result = await tmdb.discover(**args)
        elif name == "get_trending":
            result = await tmdb.trending(args.get("kind", "all"), args.get("window", "week"))
        elif name == "save_title":
            store.save_title(user_id, int(args["tmdb_id"]), args["kind"], args["title"],
                             args.get("year"), args["status"], args.get("rating"), args.get("note"))
            return f"Збережено: {args['title']} → {args['status']}"
        elif name == "remove_title":
            ok = store.remove_title(user_id, int(args["tmdb_id"]), args["kind"])
            return "Видалено" if ok else "Такого тайтлу в профілі немає"
        elif name == "save_preference":
            pid = store.add_preference(user_id, args["text"])
            return f"Збережено як pref {pid}"
        elif name == "remove_preference":
            ok = store.remove_preference(user_id, int(args["pref_id"]))
            return "Видалено" if ok else "Такого вподобання немає"
        else:  # get_profile
            return store.profile_text(user_id)
    except httpx.HTTPStatusError as e:
        raise ToolError(f"TMDB відповів {e.response.status_code}") from e
    except httpx.HTTPError as e:
        raise ToolError(f"TMDB недоступний: {type(e).__name__}") from e
    except (ValueError, TypeError) as e:
        raise ToolError(str(e)) from e

    return json.dumps(result, ensure_ascii=False)
