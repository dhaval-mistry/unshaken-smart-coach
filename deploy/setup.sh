#!/bin/bash
# Sets up UNShaken on the live server, or updates it. Safe to run again.
# It asks for what is missing, and never shows or replaces what you typed before.
# The update button in GitHub sets USC_BUTTON=yes. Then it asks nothing, and makes only the
# database changes in USC_APPROVED_CHANGES. The button's log is public, and shows a stop message.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077

private=$HOME/.unshaken
settings=$private/authentication.live.json
door=deploy/front-door/.env
# Saved in .env only at the end, so a stopped update never starts the new version later.
UNSHAKEN_VERSION=${UNSHAKEN_VERSION:-$(git rev-parse HEAD)}
export UNSHAKEN_VERSION
if [ "$(id -u)" = 0 ]; then echo "Run this as the normal user, not as root." >&2; exit 1; fi

step() { printf '\n== %s\n' "$*"; }
stop() { echo "${USC_BUTTON:+STOPPED: }$*" >&2; exit 1; }
# Reads NAME='value', and also NAME=value if somebody typed it that way.
value() { sed -n "s/^$2=//p" "$1" | tail -n 1 | sed "s/^'\(.*\)'\$/\1/; s/^\"\(.*\)\"\$/\1/"; }
# put FILE NAME VALUE replaces one line, and leaves the others alone.
put() {
  case $3 in *"'"* | *\\) stop "$2 must not contain a ' sign, or end with a \\ sign." ;; esac
  sed -i "/^$2=/d" "$1"
  printf "%s='%s'\n" "$2" "$3" >>"$1"
}
# question TEXT [hidden] repeats until there is an answer.
question() {
  if [ "${USC_BUTTON:-}" = yes ]; then stop "A setting is missing on the server: $1. Run this script there once."; fi
  answer=
  while [ -z "$answer" ]; do
    if [ "${2:-}" = hidden ]; then read -rsp "$1 (hidden): " answer; echo; else read -rp "$1: " answer; fi
  done
}
# ask FILE NAME QUESTION [hidden] asks only when the value is missing.
ask() {
  if [ -n "$(value "$1" "$2")" ]; then return; fi
  question "$3" "${4:-}"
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
fi
if ! docker info >/dev/null 2>&1; then
  sudo usermod -aG docker "$(id -un)"
  if [ "${USC_BUTTON:-}" = yes ]; then stop "Docker does not answer on the server."; fi
  echo "Docker is installed. Close this window, open a new one, and run this script again."
  exit 0
fi
# The apps must not reach the server's own SSH or AWS sign-in.
sudo install -m 755 deploy/firewall/app-firewall.sh /usr/local/sbin/app-firewall
sudo install -m 644 deploy/firewall/app-firewall.service /etc/systemd/system/app-firewall.service
sudo systemctl daemon-reload
sudo systemctl enable -q app-firewall
sudo systemctl restart app-firewall
if ! grep -q '^/swapfile ' /etc/fstab; then
  sudo rm -f /swapfile
  sudo fallocate -l 2G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile >/dev/null
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
  sudo swapon /swapfile || echo "The reserve memory starts after the next restart."
fi

step "2 of 6  Private settings"
mkdir -p "$private"
install -d -m 755 "$private/pictures"
touch .env "$door"
ask "$door" UNSHAKEN_ADDRESS "Web address, such as app.example.com"
address=$(value "$door" UNSHAKEN_ADDRESS)
if [[ ! $address =~ ^[a-z0-9-]+(\.[a-z0-9-]+)+$ ]]; then
  sed -i '/^UNSHAKEN_ADDRESS=/d' "$door"
  stop "Type only the name, in small letters, without https:// or a / sign. Run this script again."
fi
ask .env BACKUP_BUCKET "Name of the backup storage"
ask .env BACKUP_KEY_ID "Backup storage: access key ID"
ask .env BACKUP_KEY_SECRET "Backup storage: secret access key" hidden
ask .env GRAFANA_CLOUD_OTLP_ENDPOINT "Grafana Cloud: OTLP endpoint"
ask .env GRAFANA_CLOUD_INSTANCE_ID "Grafana Cloud: instance ID"
ask .env GRAFANA_CLOUD_TOKEN "Grafana Cloud: token" hidden
if [ -z "$(value .env POSTGRES_PASSWORD)" ] || [ -z "$(value .env APP_PASSWORD)" ] || [ -z "$(value .env POSTGRES_DB)" ]; then
  if docker volume inspect unshaken-smart-coach_postgres_data >/dev/null 2>&1; then
    stop "The database exists, but .env lost POSTGRES_PASSWORD, APP_PASSWORD or POSTGRES_DB. Put the old lines back first."
  fi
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
# Asks again when the file is gone, or was made for another web address.
if ! sudo grep -qF "\"https://$address\"" "$settings" 2>/dev/null; then
  question "Google client ID"; google_id=$answer
  question "Google client secret" hidden; google_secret=$answer
  question "Your Google email. Only this account can sign in"; email=$answer
  sudo rm -f "$settings.new"
  ORIGIN="https://$address" ID=$google_id SECRET=$google_secret EMAIL=$email python3 -c '
import json, os
print(json.dumps({"origin": os.environ["ORIGIN"], "google_client_id": os.environ["ID"].strip(),
                  "google_client_secret": os.environ["SECRET"].strip(), "allowed_emails": [os.environ["EMAIL"].strip()]}))
' >"$settings.new"
  # Only the API, which runs as user 10001, may read it.
  sudo chown 10001:10001 "$settings.new"
  sudo chmod 400 "$settings.new"
  sudo mv "$settings.new" "$settings"
fi

step "3 of 6  Download version ${UNSHAKEN_VERSION:0:7}"
docker compose pull -q || stop "This version is not ready. Is its GitHub run green? Nothing was changed."
docker compose -f deploy/front-door/compose.yaml up -d --quiet-pull

step "4 of 6  Database"
docker compose up -d --wait postgres
DATABASE_URL="postgresql://unshaken:$(value .env POSTGRES_PASSWORD)@postgres:5432/$(value .env POSTGRES_DB)"
export DATABASE_URL
admin() { docker compose run --rm --no-deps -T -e DATABASE_URL "$@"; }
plan=$(admin backend unshaken-db plan </dev/null) || stop "$plan" "If you went back to an older version, see \"Go back\" in deploy/go-live.md."
if [[ $plan != *'"planned_migrations": []'* ]]; then
  if [ "${USC_BUTTON:-}" = yes ]; then
    changes=$(sed -n 's/^    "\([^"]*\)",\{0,1\}$/\1/p' <<<"$plan")
    if [ -z "$changes" ]; then stop "The database plan could not be read. The database did not change."; fi
    for change in $changes; do
      case ",${USC_APPROVED_CHANGES:-}," in
        *",$change,"*) ;;
        *) stop "The database needs $change, which was not shown before the approval. The database did not change." ;;
      esac
    done
  fi
  if [[ $plan != *'"current_revision": "base"'* ]] && [ "$(sql -c 'SELECT count(*) FROM users' </dev/null)" != 0 ]; then
    echo "Making a backup before the database changes."
    docker compose run --rm --no-deps -T backup now </dev/null
  fi
  sed '/^Target/d' <<<"$plan"
  if [ "${USC_BUTTON:-}" = yes ]; then answer=yes; else read -rp "Update the database like this? Type yes: " answer; fi
  if [ "$answer" != yes ]; then stop "Stopped. The database did not change, and the old version keeps running."; fi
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
put .env UNSHAKEN_VERSION "$UNSHAKEN_VERSION"
docker compose up -d --wait
# These read their files only when they start.
docker compose up -d --wait --no-deps --force-recreate backend caddy alloy
docker compose -f deploy/front-door/compose.yaml up -d --force-recreate

sh deploy/firewall/check.sh || echo "PROBLEM: the firewall check above did not pass. The apps run, but tell the developer."
if docker compose exec -T backup backup list >/dev/null 2>&1 </dev/null; then
  echo "The backup storage answers."
else
  echo "PROBLEM: the backup storage does not answer. Check the BACKUP_ lines in .env, then run this script again."
fi
for _ in $(seq 20); do
  if [ "$(curl -s -o /dev/null -m 5 -w '%{http_code}' "https://$address/api/v1/auth/session")" = 401 ]; then
    echo "UNShaken is live: https://$address"
    exit 0
  fi
  sleep 3
done
echo "Everything runs, but https://$address does not open yet. Is its A record in GoDaddy the address of this server?"
echo "HTTPS can take a few minutes after you add the record."
