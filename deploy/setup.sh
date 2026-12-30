#!/bin/bash
# Sets up UNShaken on the live server, or updates it. Safe to run again.
# It asks for what is missing, and never shows or replaces what you typed before.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077

private=$HOME/.unshaken
settings=$private/authentication.live.json
door=deploy/front-door/.env
version=${UNSHAKEN_VERSION:-$(git rev-parse HEAD)}
if [ "$(id -u)" = 0 ]; then echo "Run this as the normal user, not as root." >&2; exit 1; fi

step() { printf '\n== %s\n' "$*"; }
value() { sed -n "s/^$2='\(.*\)'\$/\1/p" "$1"; }
# put FILE NAME VALUE replaces one line, and leaves the others alone.
put() {
  case $3 in *"'"*) echo "$2 must not contain a ' sign." >&2; exit 1 ;; esac
  sed -i "/^$2=/d" "$1"
  printf "%s='%s'\n" "$2" "$3" >>"$1"
}
# ask FILE NAME QUESTION [hidden] asks only when the value is missing.
ask() {
  if [ -n "$(value "$1" "$2")" ]; then return; fi
  answer=
  while [ -z "$answer" ]; do
    if [ "${4:-}" = hidden ]; then read -rsp "$3 (hidden): " answer; echo; else read -rp "$3: " answer; fi
  done
  put "$1" "$2" "$answer"
}
sql() { docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -qAt -U unshaken -d "$(value .env POSTGRES_DB)" "$@"; }

step "1 of 6  Docker and reserve memory"
if ! command -v docker >/dev/null; then
  sudo install -m 0755 -d /etc/apt/keyrings
  sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  sudo chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" |
    sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
  sudo apt-get update -q
  sudo apt-get install -yq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  sudo usermod -aG docker "$USER"
fi
if ! docker info >/dev/null 2>&1; then
  echo "Docker is installed. Close this window, open a new one, and run this script again."
  exit 0
fi
if [ ! -e /swapfile ]; then
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile >/dev/null
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
  sudo swapon /swapfile || echo "The reserve memory starts after the next restart."
fi

step "2 of 6  Private settings"
mkdir -p "$private"
install -d -m 755 "$private/pictures"
touch .env "$door"
ask "$door" UNSHAKEN_ADDRESS "Web address, without https://"
ask .env BACKUP_BUCKET "Name of the backup storage"
ask .env BACKUP_KEY_ID "Backup storage: access key ID"
ask .env BACKUP_KEY_SECRET "Backup storage: secret access key" hidden
ask .env GRAFANA_CLOUD_OTLP_ENDPOINT "Grafana Cloud: OTLP endpoint"
ask .env GRAFANA_CLOUD_INSTANCE_ID "Grafana Cloud: instance ID"
ask .env GRAFANA_CLOUD_TOKEN "Grafana Cloud: token" hidden
if [ -z "$(value .env POSTGRES_PASSWORD)" ]; then
  put .env POSTGRES_USER unshaken
  put .env POSTGRES_DB unshaken_smart_coach
  put .env APP_PASSWORD "$(openssl rand -hex 24)"
  put .env POSTGRES_PASSWORD "$(openssl rand -hex 24)"
fi
put .env BACKEND_CONTAINER_DATABASE_URL "postgresql://usc_runtime:$(value .env APP_PASSWORD)@postgres:5432/$(value .env POSTGRES_DB)"
put .env BACKEND_CONTAINER_OTEL_SDK_DISABLED false
put .env COMPOSE_FILE compose.yaml:compose.auth.yaml:deploy/compose.live.yaml
put .env COMPOSE_PROFILES observability
put .env USC_LOCAL_AUTH_FILE "$settings"
put .env USC_EXERCISE_PICTURES "$private/pictures"
put .env UNSHAKEN_VERSION "$version"
if ! sudo test -e "$settings"; then
  read -rp "Google client ID: " google_id
  read -rsp "Google client secret (hidden): " google_secret; echo
  read -rp "Your Google email. Only this account can sign in: " email
  ORIGIN="https://$(value "$door" UNSHAKEN_ADDRESS)" ID=$google_id SECRET=$google_secret EMAIL=$email python3 -c '
import json, os
print(json.dumps({"origin": os.environ["ORIGIN"], "google_client_id": os.environ["ID"].strip(),
                  "google_client_secret": os.environ["SECRET"].strip(), "allowed_emails": [os.environ["EMAIL"].strip()]}))
' >"$settings.new"
  # Only the API, which runs as user 10001, may read it.
  sudo chown 10001:10001 "$settings.new"
  sudo chmod 400 "$settings.new"
  sudo mv "$settings.new" "$settings"
fi

step "3 of 6  Download version ${version:0:7}"
docker compose pull -q
docker compose -f deploy/front-door/compose.yaml up -d --quiet-pull

step "4 of 6  Database"
docker compose up -d --wait postgres
DATABASE_URL="postgresql://unshaken:$(value .env POSTGRES_PASSWORD)@postgres:5432/$(value .env POSTGRES_DB)"
export DATABASE_URL
admin() { docker compose run --rm --no-deps -T -e DATABASE_URL "$@"; }
plan=$(admin backend unshaken-db plan </dev/null)
if [[ $plan != *'"planned_migrations": []'* ]]; then
  if [[ $plan != *'"current_revision": "base"'* ]] && [ "$(sql -c 'SELECT count(*) FROM users' </dev/null)" != 0 ]; then
    echo "Making a backup before the database changes."
    docker compose run --rm --no-deps -T backup now </dev/null
  fi
  sed '/^Target/d' <<<"$plan"
  read -rp "Update the database like this? Type yes: " answer
  if [ "$answer" != yes ]; then echo "Stopped. The database did not change."; exit 1; fi
  admin backend unshaken-db upgrade --approve-target "$(sed -n 's/^Target confirmation token: //p' <<<"$plan")" </dev/null | tail -n 1
fi
sql <scripts/app-login.sql
echo "ALTER ROLE usc_runtime PASSWORD '$(value .env APP_PASSWORD)';" | sql

step "5 of 6  Exercises and pictures"
if [ ! -e "$private/pictures/open-exercises.json" ]; then
  docker run --rm -v "$PWD/backend/scripts:/code:ro" -v "$private/pictures:/out" python:3.12-slim \
    sh -c 'umask 022 && pip install -q --root-user-action=ignore "pillow==12.*" && python /code/convert_open_exercises.py /out' </dev/null
fi
if [ "$(sql -c 'SELECT count(*) FROM provider_exercises' </dev/null)" = 0 ]; then
  admin -v "$private/pictures:/pictures:ro" backend python -m app.exercise_import /pictures/open-exercises.json --save </dev/null | tail -n 1
fi
unset DATABASE_URL

step "6 of 6  Start"
docker compose up -d --wait
# These read their rules only when they start.
docker compose up -d --wait --no-deps --force-recreate caddy alloy
docker compose -f deploy/front-door/compose.yaml up -d --force-recreate

if docker compose exec -T backup backup list >/dev/null 2>&1 </dev/null; then
  echo "The backup storage answers."
else
  echo "PROBLEM: the backup storage does not answer. Check the BACKUP_ lines in .env, then run this script again."
fi
address=$(value "$door" UNSHAKEN_ADDRESS)
for _ in $(seq 20); do
  if [ "$(curl -s -o /dev/null -m 5 -w '%{http_code}' "https://$address/api/v1/auth/session")" = 401 ]; then
    echo "UNShaken is live: https://$address"
    exit 0
  fi
  sleep 3
done
echo "Everything runs, but https://$address does not open yet. Is its A record in GoDaddy the address of this server?"
echo "HTTPS can take a few minutes after you add the record."
