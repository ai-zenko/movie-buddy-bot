#!/usr/bin/env bash
# Installs Movie Buddy Bot on a fresh Debian/Ubuntu server (e.g. Google Cloud e2-micro)
# and runs it as a systemd service that starts on boot and restarts on failure.
#
# Run on the server:
#   first time: deploy/bootstrap.sh (see README); later: sudo bash /opt/movie-buddy-bot/deploy/install.sh
# Re-running it updates the code and keeps the existing keys.
set -euo pipefail

REPO_URL="git@github.com:ai-zenko/movie-buddy-bot.git"
APP_DIR="/opt/movie-buddy-bot"
DATA_DIR="/var/lib/movie-buddy-bot"
ENV_FILE="/etc/movie-buddy-bot.env"
SERVICE="movie-buddy-bot"
APP_USER="moviebuddy"

if [[ $EUID -ne 0 ]]; then
  echo "Запусти через sudo" >&2
  exit 1
fi

echo "==> Встановлюю системні пакети"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq git python3 python3-venv python3-pip >/dev/null

# e2-micro has 1 GB RAM: a small swap file keeps pip installs from running out of memory.
if ! swapon --show | grep -q /swapfile; then
  echo "==> Додаю swap 1 ГБ"
  fallocate -l 1G /swapfile && chmod 600 /swapfile && mkswap /swapfile >/dev/null && swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

id "$APP_USER" &>/dev/null || useradd --system --home "$DATA_DIR" --shell /usr/sbin/nologin "$APP_USER"
mkdir -p "$DATA_DIR" && chown "$APP_USER:$APP_USER" "$DATA_DIR"

echo "==> Завантажую код"
if [[ -d "$APP_DIR/.git" ]]; then
  git -C "$APP_DIR" pull --ff-only -q
else
  git clone -q "$REPO_URL" "$APP_DIR"
fi

echo "==> Встановлюю Python-залежності"
python3 -m venv "$APP_DIR/.venv"
"$APP_DIR/.venv/bin/pip" install -q --upgrade pip
"$APP_DIR/.venv/bin/pip" install -q -r "$APP_DIR/requirements.txt"

if [[ ! -f "$ENV_FILE" ]]; then
  echo
  echo "==> Тепер ключі. Те, що вводиш, не відображається на екрані — так і треба."
  ask() {  # ask VAR "prompt" [hidden]
    local value=""
    while true; do
      if [[ "${3:-}" == hidden ]]; then
        read -r -s -p "$2: " value </dev/tty; echo
      else
        read -r -p "$2: " value </dev/tty
      fi
      [[ -n "$value" || "${3:-}" == optional || "${4:-}" == optional ]] && break
    done
    [[ -n "$value" ]] && printf '%s=%s\n' "$1" "$value" >> "$ENV_FILE.tmp"
    return 0
  }
  umask 077
  : > "$ENV_FILE.tmp"
  ask TELEGRAM_BOT_TOKEN "Токен бота від @BotFather" hidden
  ask TMDB_API_KEY "Ключ TMDB (необов'язково — Enter, щоб пропустити)" hidden optional
  ask ANTHROPIC_API_KEY "Ключ Claude API" hidden
  ask ALLOWED_USER_IDS "Твій Telegram ID (з @userinfobot; кілька — через кому)"
  echo "DB_PATH=$DATA_DIR/movie_buddy.db" >> "$ENV_FILE.tmp"
  mv "$ENV_FILE.tmp" "$ENV_FILE"
  chown root:"$APP_USER" "$ENV_FILE"
  chmod 640 "$ENV_FILE"
else
  echo "==> Ключі вже збережені в $ENV_FILE — залишаю їх"
fi

echo "==> Налаштовую автозапуск"
cat > "/etc/systemd/system/$SERVICE.service" <<EOF
[Unit]
Description=Movie Buddy Telegram bot
After=network-online.target
Wants=network-online.target

[Service]
User=$APP_USER
WorkingDirectory=$APP_DIR
EnvironmentFile=$ENV_FILE
ExecStart=$APP_DIR/.venv/bin/python -m bot.main
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable -q "$SERVICE"
systemctl restart "$SERVICE"
sleep 5

if systemctl is-active -q "$SERVICE"; then
  echo
  echo "✅ Бот запущений! Напиши йому /start у Telegram."
  echo "   Логи:      sudo journalctl -u $SERVICE -f"
  echo "   Оновити:   sudo bash /opt/movie-buddy-bot/deploy/install.sh"
  echo "   Змінити ключі: sudo nano $ENV_FILE && sudo systemctl restart $SERVICE"
else
  echo "❌ Бот не стартував. Ось останні логи:"
  journalctl -u "$SERVICE" -n 30 --no-pager
  exit 1
fi
