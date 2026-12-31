#!/bin/bash
# Says who may sign in to UNShaken on the live server.
#   bash deploy/sign-in.sh open      everyone with a Google account
#   bash deploy/sign-in.sh closed    only the emails on the owner's list
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077

who=${1:-}
case $who in open | closed) ;; *) echo "Use: bash deploy/sign-in.sh open | closed" >&2; exit 2 ;; esac
settings=$HOME/.unshaken/authentication.live.json
if ! sudo test -s "$settings"; then echo "Run bash deploy/setup.sh first." >&2; exit 1; fi

trap 'rm -f "$settings.new"' EXIT
# The new file replaces the old one only when it is complete. Nothing in it is shown.
sudo cat "$settings" | python3 -c '
import json, sys
values = json.load(sys.stdin)
values.pop("open_to_everyone", None)
if not values.get("allowed_emails"):
    sys.exit("The settings file has no allowed emails. Nothing was changed.")
if sys.argv[1] == "open":
    values["open_to_everyone"] = True
print(json.dumps(values))
' "$who" >"$settings.new"
# Only the API, which runs as user 10001, may read it.
sudo chown 10001:10001 "$settings.new"
sudo chmod 400 "$settings.new"
sudo mv "$settings.new" "$settings"

# They read the file only when they start. If that fails, the check below still tells the truth.
docker compose up -d --wait --no-deps --force-recreate backend caddy || echo "The restart had a problem." >&2
# Ask the running app itself, so this never claims more than what is true.
now=$(docker compose exec -T backend python -c '
from app.auth.settings import load_auth_settings
print("closed" if load_auth_settings().needs_email else "open")
' 2>/dev/null </dev/null || true)
if [ "$now" != "$who" ]; then
  echo "PROBLEM: sign-in is not $who. Run bash deploy/setup.sh, then this command again." >&2
  exit 1
fi
if [ "$who" = open ]; then
  echo "Sign-in is open: everyone with a Google account can join."
else
  echo "Sign-in is closed: only the emails on your list can sign in. Others stay signed in for up to 8 hours."
fi
