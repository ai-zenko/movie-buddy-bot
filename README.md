# 🍿 Movie Buddy

Персональний кінопорадник: радить фільми й серіали саме під твій смак, з даними з TMDB.

Є два способи ним користуватись:

| | Коштує | Що потрібно |
|---|---|---|
| **A. Конектор TMDB для Claude / Claude Duet** (основний) | 0 грн понад підписку Claude | ключ TMDB, безкоштовний Google Cloud Run |
| **B. Окремий Telegram-бот** | платний Claude API | ключ TMDB, токен бота, ключ Claude API, сервер |

## A. Конектор TMDB для Claude і Claude Duet

Конектор — невеликий сервер, через який Claude сам ходить у TMDB: шукає фільми й серіали,
дивиться творців, сезони, коли вийде нова серія, рейтинги, де дивитись в Україні і що схоже.
Модель працює на твоїй підписці Claude, тож ключ Claude API не потрібен. Пам'ять про ваш смак
зберігає сам Claude (Duet або проєкт «Кіно»).

**1. Ключ TMDB.** На [themoviedb.org/settings/api](https://www.themoviedb.org/settings/api)
обери особисте (некомерційне) використання і заповни всі поля форми. Якщо сторінка «висить»,
зроби це з комп'ютера, вимкнувши VPN і блокувальник реклами.

**2. Запуск на Google Cloud Run** (безкоштовний ліміт). На макбуці, де є `gcloud`:

```bash
gcloud auth login
gcloud config set project ID_ПРОЄКТУ
./deploy/deploy-connector.sh
```

Скрипт попросить ключ TMDB (на екрані не видно) і в кінці покаже адресу виду
`https://movie-connector-....run.app/<секрет>`. Нікому її не показуй. Повторний запуск
оновлює код, а ключ і адреса лишаються.

Простіше за все попросити Claude Code на макбуці: «Склонуй github.com/ai-zenko/movie-buddy-bot
і розгорни конектор за розділом A з README».

**3. Підключення в Claude.** **Налаштування → Конектори → Додати свій конектор**:
назва `TMDB`, адреса з кроку 2. Потім увімкни його в Claude Duet або в чаті.

## B. Telegram-бот

### Як працює

- **Claude** (`claude-opus-5-5`) веде розмову, вивчає твій смак і підбирає тайтли.
- **TMDB** дає дані про фільми й серіали: жанри, творців, ключові слова, рейтинги, схожі тайтли
  і де дивитись (`watch/providers` для регіону `UA`).
- **SQLite** пам'ятає, що ти бачив, як оцінив, що не радити, твої підписки та вподобання.

Просто пиши боту звичайними словами:
- «Обожнюю *Темряву* і *Інтерстеллар*, *Відьмак* не зайшов»
- «Що глянути сьогодні з дівчиною, є година з хвостиком?»
- «Маю Netflix і Megogo»

Команди: `/profile` показує, що бот про тебе знає, `/new` починає розмову заново (смак не забувається).

### Запуск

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

### Безкоштовний сервер у Google Cloud

У Google Cloud є «Always Free»: одна машина e2-micro безкоштовно назавжди. Карту при реєстрації
просять, але в межах безкоштовного ліміту гроші не списуються.

1. Зайди на [console.cloud.google.com](https://console.cloud.google.com) через свій Google-акаунт.
2. **Compute Engine → VM instances → Create instance** і вибери:
   - **Region:** `us-central1`, `us-west1` або `us-east1` (тільки в них безкоштовно)
   - **Machine type:** `e2-micro`
   - **Boot disk:** Debian 12, **Standard persistent disk**, 10–30 ГБ
3. Коли машина створиться, натисни **SSH** навпроти неї: відкриється термінал у браузері.
4. Встав у термінал цей блок повністю, натисни Enter і роби, що він каже:

```bash
sudo bash <<'EOF'
set -euo pipefail
apt-get update -qq && apt-get install -y -qq git openssh-client >/dev/null
mkdir -p /root/.ssh && chmod 700 /root/.ssh
[ -f /root/.ssh/movie_buddy ] || ssh-keygen -t ed25519 -N "" -q -C movie-buddy-server -f /root/.ssh/movie_buddy
printf 'Host github.com\n  IdentityFile /root/.ssh/movie_buddy\n  StrictHostKeyChecking accept-new\n' > /root/.ssh/config
echo; echo "=== Скопіюй рядок нижче і додай його на GitHub як Deploy key ==="; echo
cat /root/.ssh/movie_buddy.pub
echo; echo "https://github.com/ai-zenko/movie-buddy-bot/settings/keys/new"
read -r -p "Коли додаси — натисни Enter " </dev/tty
[ -d /opt/movie-buddy-bot/.git ] || git clone -q git@github.com:ai-zenko/movie-buddy-bot.git /opt/movie-buddy-bot
bash /opt/movie-buddy-bot/deploy/install.sh
EOF
```

   Скрипт покаже рядок, що починається з `ssh-ed25519`. Це ключ «тільки для читання» для цього
   сервера, він не секретний. Відкрий посилання, яке покаже скрипт, встав рядок у поле **Key**,
   у **Title** напиши `server` і натисни **Add key**. Галочку «Allow write access» не став. Потім
   повернись у термінал, натисни Enter і введи ключі, коли скрипт попросить.

Так репозиторій лишається приватним: код може скачати тільки твій сервер.

Оновити бота до свіжої версії (ключі лишаються): `sudo bash /opt/movie-buddy-bot/deploy/install.sh`.
Логи: `sudo journalctl -u movie-buddy-bot -f`.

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
| `connector/server.py` | Конектор TMDB для Claude (MCP-сервер) |
| `deploy/deploy-connector.sh` | Розгортання конектора на Cloud Run |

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
