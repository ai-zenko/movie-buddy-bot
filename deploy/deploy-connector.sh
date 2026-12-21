#!/usr/bin/env bash
# Deploys the TMDB connector to Google Cloud Run (free tier) and prints the URL
# to add in Claude: Settings -> Connectors -> Add custom connector.
# Needs gcloud signed in (gcloud auth login) with a project selected.
# Re-running it redeploys the code and keeps the key and the URL.
set -euo pipefail

SERVICE="movie-connector"
REGION="${REGION:-us-central1}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

PROJECT="$(gcloud config get-value project 2>/dev/null)"
if [[ -z "$PROJECT" ]]; then
  echo "Вибери проєкт: gcloud config set project ID_ПРОЄКТУ" >&2
  exit 1
fi
echo "==> Проєкт: $PROJECT, регіон: $REGION"

gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com --quiet

if gcloud run services describe "$SERVICE" --region "$REGION" >/dev/null 2>&1; then
  echo "==> Сервіс уже є: оновлюю код, ключ і адреса лишаються"
  ENV_ARGS=()
  TOKEN="$(gcloud run services describe "$SERVICE" --region "$REGION" --format=json \
    | python3 -c 'import json,sys; e=json.load(sys.stdin)["spec"]["template"]["spec"]["containers"][0].get("env",[]); print(next((x["value"] for x in e if x["name"]=="CONNECTOR_TOKEN"),""))')"
else
  read -r -s -p "Ключ TMDB (API Key або Read Access Token; не відображається): " TMDB_KEY </dev/tty; echo
  [[ -n "$TMDB_KEY" ]] || { echo "Ключ порожній" >&2; exit 1; }
  TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')"
  ENV_ARGS=(--set-env-vars "TMDB_API_KEY=$TMDB_KEY,CONNECTOR_TOKEN=$TOKEN,WATCH_REGION=UA")
fi

gcloud run deploy "$SERVICE" \
  --source "$ROOT" \
  --region "$REGION" \
  --allow-unauthenticated \
  --min-instances 0 --max-instances 1 \
  --memory 256Mi --cpu 1 \
  "${ENV_ARGS[@]}" \
  --quiet

URL="$(gcloud run services describe "$SERVICE" --region "$REGION" --format='value(status.url)')"
echo
echo "✅ Конектор працює. Додай у Claude (Налаштування → Конектори → Додати свій конектор):"
echo
echo "   $URL/$TOKEN"
echo
echo "Нікому не показуй цю адресу: з нею будь-хто може користуватись твоїм ключем TMDB."
