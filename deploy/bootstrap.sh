#!/usr/bin/env bash
# First install from a PRIVATE repository: creates a read-only deploy key on the server,
# waits until it is added to GitHub, clones the repo and runs deploy/install.sh.
# The same text is pasted on the server as one command (see README).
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
