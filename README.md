# 🍿 Movie Buddy Bot

Telegram-бот, що радить фільми й серіали саме під твій смак. Він розуміє більше, ніж «схожий жанр»:
режисера, атмосферу, темп, структуру сюжету, твій настрій і скільки маєш часу. Шукає по всіх
платформах і підказує, де дивитись легально в Україні.

## Як працює

- **Claude** (`claude-opus-5-5`) веде розмову, вивчає твій смак і підбирає тайтли.
- **TMDB** дає дані про фільми й серіали: жанри, творців, ключові слова, рейтинги, схожі тайтли
  і де дивитись (`watch/providers` для регіону `UA`).
- **SQLite** пам'ятає, що ти бачив, як оцінив, що не радити, твої підписки та вподобання.

Просто пиши боту звичайними словами:
- «Обожнюю *Темряву* і *Інтерстеллар*, *Відьмак* не зайшов»
- «Що глянути сьогодні з дівчиною, є година з хвостиком?»
- «Маю Netflix і Megogo»

Команди: `/profile` показує, що бот про тебе знає, `/new` починає розмову заново (смак не забувається).

## Запуск

1. Отримай ключі:
   - **Токен бота**: напиши [@BotFather](https://t.me/BotFather), `/newbot`.
   - **TMDB**: зареєструйся на [themoviedb.org](https://www.themoviedb.org/settings/api) і візьми API Key або Read Access Token.
   - **Claude API**: [console.anthropic.com](https://console.anthropic.com).
   - **Свій Telegram ID**: напиши [@userinfobot](https://t.me/userinfobot).
2. Налаштуй і запусти:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # заповни значення
python -m bot.main
```

Бот відповідає тільки тим, чиї ID записані в `ALLOWED_USER_IDS`, щоб ніхто інший не витрачав твій ключ Claude.

## Безкоштовний сервер у Google Cloud

У Google Cloud є «Always Free»: одна машина e2-micro безкоштовно назавжди. Карту при реєстрації
просять, але в межах безкоштовного ліміту гроші не списуються.

1. Зайди на [console.cloud.google.com](https://console.cloud.google.com) через свій Google-акаунт.
2. **Compute Engine → VM instances → Create instance** і вибери:
   - **Region:** `us-central1`, `us-west1` або `us-east1` (тільки в них безкоштовно)
   - **Machine type:** `e2-micro`
   - **Boot disk:** Debian 12, **Standard persistent disk**, 10–30 ГБ
3. Коли машина створиться, натисни **SSH** навпроти неї: відкриється термінал у браузері.
4. Встав одну команду, потім по черзі введи ключі, коли скрипт попросить:

```bash
curl -fsSL https://raw.githubusercontent.com/ai-zenko/movie-buddy-bot/main/deploy/install.sh | sudo bash
```

Ця ж команда оновлює бота до свіжої версії, а збережені ключі лишаються. Логи можна дивитись так:
`sudo journalctl -u movie-buddy-bot -f`.

## Тести

```bash
pip install -r requirements-dev.txt
pytest -q
```

## Структура

| Файл | Що робить |
|---|---|
| `bot/main.py` | Telegram: команди, повідомлення, індикатор «друкує» |
| `bot/brain.py` | Системний промпт і цикл розмови з Claude та інструментами |
| `bot/tools.py` | Інструменти для Claude: пошук, деталі, підбір, тренди, профіль |
| `bot/tmdb.py` | Клієнт TMDB |
| `bot/db.py` | SQLite: переглянуте, вподобання, історія розмови |

## ⚠️ Перед комерційним запуском

Зараз ключ TMDB оформлений для **особистого (некомерційного)** використання. Якщо бот почне
заробляти (реклама, підписка, платні функції):

- [ ] Оформити комерційну ліцензію TMDB і замінити `TMDB_API_KEY` на сервері
      (`sudo nano /etc/movie-buddy-bot.env && sudo systemctl restart movie-buddy-bot`).
- [ ] Перевірити вимоги TMDB до атрибуції (логотип і згадка TMDB у боті).

## Ідеї на далі

- Кнопки 👍/👎 під кожною порадою
- Імпорт історії переглядів з Netflix (CSV) або Letterboxd
- Щотижнева персональна добірка новинок
