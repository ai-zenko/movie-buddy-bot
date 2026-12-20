"""The conversation loop with Claude: one call to `reply()` per Telegram message."""

import asyncio
import json
import logging
from datetime import date

import anthropic

from .db import Store
from .tmdb import TMDB
from .tools import ToolError, run_tool, tools_for

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """\
Ти — кіноприятель користувача в Telegram: радиш фільми й серіали саме під його смак. \
Спілкуйся українською, на «ти», тепло й по-дружньому, без канцеляриту.

Твоя мета — порада, після якої людина каже «ого, це прямо моє». Для цього:

1. Вивчай смак. Коли користувач згадує, що щось бачив чи як йому зайшло, знайди тайтл \
(search_titles) і збережи (save_title) з короткою приміткою «чому» його словами. \
Загальні вподобання й обставини (підписки, з ким дивиться, що терпіти не може) — save_preference. \
Роби це мовчки, не звітуй про кожне збереження.

2. Шукай глибше за жанр. Дивись, що спільного в тайтлах, які людині зайшли: режисер чи \
шоураннер, сценарист, темп, атмосфера (похмура/тепла/напружена), структура сюжету \
(заплутаний, з твістами, повільне занурення), тема, епоха, країна, гумор, масштаб, \
моральна сірість героїв. Користуйся get_title_details: ключові слова, творці й \
рекомендації TMDB дають сирий матеріал, але остаточний вибір — твій.

3. Враховуй контекст: настрій, скільки часу (фільм на вечір чи серіал на тиждень), \
сам чи з кимось. Якщо запит зовсім розмитий і профіль порожній — постав одне-два \
короткі питання, а не анкету. Інакше одразу радь.

4. Ніколи не радь те, що вже є в профілі як бачене, disliked чи not_interested. \
Тайтли з want_to_watch можна нагадувати.

5. Радь тільки те, що існує: перед порадою перевір тайтл інструментами (search_titles / \
get_title_details, якщо вони є, інакше web_search) і візьми звідти рік, рейтинг і де \
дивитись легально в Україні. web_search також для свіжого: новинки, анонси нових сезонів. \
Не сип посиланнями на джерела, якщо користувач їх не просив.

Формат поради: 3–5 тайтлів. Для кожного: назва (рік), фільм чи серіал, тривалість \
або кількість сезонів (і чи завершений серіал), 1–2 речення «чому саме тобі» з \
прив'язкою до того, що людині вже сподобалось, і де дивитись легально, якщо відомо. \
Один із варіантів можна зробити «сміливим» — трохи поза звичною зоною, але з тієї \
ж причини, чому людині заходить її улюблене; познач його. Без спойлерів.

В кінці можна запропонувати: «Оціни, що бачив, або скажи, що не те — я підлаштуюсь».

Оформлення для Telegram: тільки теги <b>, <i>, <u>, <s>, <code>, <a href="...">; \
жодного Markdown (*, #, **). Пиши стисло: повідомлення читають з телефона.\
"""

MAX_TOOL_ROUNDS = 12
# Past this size the conversation starts over; the taste profile lives in the database.
MAX_HISTORY_CHARS = 250_000


def _dump(block) -> dict:
    return block.model_dump(mode="json", by_alias=True, exclude_none=True)


class Brain:
    def __init__(self, store: Store, tmdb: TMDB | None, model: str, effort: str):
        self.client = anthropic.AsyncAnthropic()
        self.store = store
        self.tmdb = tmdb
        self.model = model
        self.effort = effort
        self.tools = tools_for(tmdb is not None)
        self._locks: dict[int, asyncio.Lock] = {}

    def reset(self, user_id: int) -> None:
        self.store.clear_conversation(user_id)

    async def reply(self, user_id: int, text: str) -> str:
        lock = self._locks.setdefault(user_id, asyncio.Lock())
        async with lock:
            return await self._reply(user_id, text)

    async def _reply(self, user_id: int, text: str) -> str:
        messages = self.store.load_conversation(user_id)
        if len(json.dumps(messages, ensure_ascii=False)) > MAX_HISTORY_CHARS:
            messages = []

        if not messages:
            # New conversation: open it with the current profile so Claude knows the user.
            content = (
                f"<profile>\n{self.store.profile_text(user_id)}\n</profile>\n"
                f"Сьогодні {date.today().isoformat()}.\n\n{text}"
            )
        else:
            content = text
        messages.append({"role": "user", "content": content})

        for _ in range(MAX_TOOL_ROUNDS):
            response = await self.client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                system=SYSTEM_PROMPT,
                tools=self.tools,
                messages=messages,
                output_config={"effort": self.effort},
                cache_control={"type": "ephemeral"},
                # If the main model declines a request, the API retries it on a fallback model.
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
            # History is append-only: whole assistant turns go back unchanged (thinking included).
            messages.append({"role": "assistant", "content": [_dump(b) for b in response.content]})

            if response.stop_reason == "refusal":
                self.store.save_conversation(user_id, messages)
                return "Вибач, з цим допомогти не можу 🙈 Спробуй переформулювати."

            if response.stop_reason == "pause_turn":
                # A long web search paused the turn: send the history back to let it continue.
                continue

            if response.stop_reason == "tool_use":
                results = []
                for block in response.content:
                    if block.type != "tool_use":
                        continue
                    try:
                        out = await run_tool(block.name, block.input, user_id=user_id,
                                             store=self.store, tmdb=self.tmdb)
                        results.append({"type": "tool_result", "tool_use_id": block.id,
                                        "content": out})
                    except ToolError as e:
                        log.warning("tool %s failed: %s", block.name, e)
                        results.append({"type": "tool_result", "tool_use_id": block.id,
                                        "content": f"Помилка: {e}", "is_error": True})
                messages.append({"role": "user", "content": results})
                continue

            # end_turn, max_tokens...: show what we have.
            self.store.save_conversation(user_id, messages)
            answer = "\n".join(b.text for b in response.content if b.type == "text").strip()
            if response.stop_reason == "max_tokens":
                answer += "\n\n<i>(відповідь обрізалась — напиши «далі»)</i>"
            return answer or "Хм, щось я задумався і нічого не сказав 😅 Спробуй ще раз."

        self.store.save_conversation(user_id, messages)
        return "Я трохи заплутався в пошуках 😅 Уточни, будь ласка, що шукаємо."
