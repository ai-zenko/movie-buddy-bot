"""Telegram entry point: python -m bot.main"""

import asyncio
import logging
import re

import anthropic
from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatAction, ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

from .brain import Brain
from .config import load_config
from .db import Store
from .tmdb import TMDB

log = logging.getLogger("movie_buddy")

WELCOME = (
    "Привіт! Я твій кіноприятель 🍿\n\n"
    "Розкажи, що ти вже дивився і що зайшло (або не зайшло) — і я підберу фільми й серіали "
    "саме під тебе, з усіх платформ, і поясню, чому саме це.\n\n"
    "Наприклад:\n"
    "• <i>Обожнюю «Темряву» і «Інтерстеллар», «Відьмак» не зайшов</i>\n"
    "• <i>Що глянути сьогодні з дівчиною, є година з хвостиком?</i>\n"
    "• <i>Хочу щось як «Пуститися берега», але легше</i>\n\n"
    "Команди: /profile — що я про тебе знаю, /new — почати розмову заново "
    "(смак я не забуду)."
)

TG_LIMIT = 4000


def split_message(text: str, limit: int = TG_LIMIT) -> list[str]:
    parts = []
    while len(text) > limit:
        cut = text.rfind("\n\n", 0, limit)
        if cut < limit // 2:
            cut = text.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = limit
        parts.append(text[:cut])
        text = text[cut:].lstrip("\n")
    parts.append(text)
    return [p for p in parts if p.strip()]


async def send(message: Message, text: str) -> None:
    for part in split_message(text):
        try:
            await message.answer(part)
        except TelegramBadRequest:
            # Broken HTML from the model: send as plain text without the tags.
            await message.answer(re.sub(r"</?[a-zA-Z][^>]*>", "", part), parse_mode=None)


async def keep_typing(bot: Bot, chat_id: int) -> None:
    while True:
        await bot.send_chat_action(chat_id, ChatAction.TYPING)
        await asyncio.sleep(4)


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    cfg = load_config()
    store = Store(cfg.db_path)
    tmdb = TMDB(cfg.tmdb_key, cfg.watch_region) if cfg.tmdb_key else None
    if tmdb is None:
        log.info("TMDB_API_KEY не задано: бот шукає фільми через веб-пошук")
    brain = Brain(store, tmdb, cfg.model, cfg.effort)

    bot = Bot(cfg.telegram_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    allowed = F.from_user.id.in_(cfg.allowed_user_ids)

    @dp.message(CommandStart(), allowed)
    async def on_start(message: Message) -> None:
        await message.answer(WELCOME)

    @dp.message(Command("new"), allowed)
    async def on_new(message: Message) -> None:
        brain.reset(message.from_user.id)
        await message.answer("Починаємо з чистого аркуша 🧹 Твій смак я пам'ятаю. Що шукаємо?")

    @dp.message(Command("profile"), allowed)
    async def on_profile(message: Message) -> None:
        text = store.profile_text(message.from_user.id)
        await send(message, f"<b>Що я про тебе знаю:</b>\n<code>{_escape(text)}</code>")

    @dp.message(F.text, allowed)
    async def on_text(message: Message) -> None:
        typing = asyncio.create_task(keep_typing(bot, message.chat.id))
        try:
            answer = await brain.reply(message.from_user.id, message.text)
        except anthropic.RateLimitError:
            answer = "Забагато запитів до Claude, дай мені хвилинку і спробуй ще раз 🙏"
        except anthropic.APIError as e:
            log.exception("Claude API error")
            answer = f"Щось пішло не так з Claude ({type(e).__name__}). Спробуй ще раз трохи згодом."
        finally:
            typing.cancel()
        await send(message, answer)

    @dp.message(~allowed)
    async def on_stranger(message: Message) -> None:
        log.info("Ignored message from user %s", message.from_user and message.from_user.id)
        await message.answer("Це приватний бот 🙂")

    log.info("Bot started")
    try:
        await dp.start_polling(bot)
    finally:
        if tmdb:
            await tmdb.close()


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


if __name__ == "__main__":
    asyncio.run(main())
