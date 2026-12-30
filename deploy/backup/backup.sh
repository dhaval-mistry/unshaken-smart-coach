#!/bin/sh
# Copies the database to private storage every night, and brings a copy back.
#   backup now               make a copy now
#   backup list              show the copies
#   backup restore [NAME]    put a copy (the newest, or NAME) into a new database
set -eu
umask 077

STORE="store:${BACKUP_BUCKET:?Set BACKUP_BUCKET}/database"
KEEP_DAYS=14
NIGHT=$((9 * 3600))   # 09:00 UTC, which is 4 or 5 in the morning in Ohio
DAY=86400

# The file being copied holds real data, so it never stays here.
file=
trap 'rm -f "$file"' EXIT
trap 'exit 1' INT TERM

say() { echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $*"; }
# Fails when the storage does not answer. That must never look like "no copies yet".
copies() {
  found=$(rclone lsf "$STORE/" --files-only) || return 1
  echo "$found" | sed -n '/^unshaken-[0-9]\{8\}T[0-9]\{6\}Z\.dump$/p' | sort
}
made_at() { stamp=${1#unshaken-}; date -u -D %Y%m%dT%H%M%SZ -d "${stamp%.dump}" +%s; }

# A copy dated in the future comes from a wrong clock, so it does not count.
newest_of() { echo "$1" | awk -v now="unshaken-$(date -u +%Y%m%dT%H%M%SZ).dump" '$0 <= now' | tail -n 1; }

make_copy() {
  # A new, empty database must never become the newest copy, or push out the good ones.
  if [ "$(psql -Atc 'SELECT count(*) FROM (SELECT FROM users LIMIT 1) one')" != 1 ]; then
    say "no backup made: the database has no users, or does not answer"
    return 1
  fi
  file=$(mktemp)
  name="unshaken-$(date -u +%Y%m%dT%H%M%SZ).dump"
  # Every step must work before the copy counts.
  if pg_dump --format=custom --file="$file" && pg_restore --list "$file" >/dev/null &&
    rclone copyto "$file" "$STORE/$name"; then
    rm -f "$file"
    say "backup saved: $name"
  else
    rm -f "$file"
    say "backup FAILED"
    return 1
  fi
}

# Runs only after a new copy is saved, so failing backups never remove the old ones.
remove_old() {
  limit=$(($(date +%s) - KEEP_DAYS * DAY))
  all=$(copies) || return 1
  for old in $all; do
    if [ "$(made_at "$old")" -lt "$limit" ]; then
      rclone deletefile "$STORE/$old" && say "old backup removed: $old"
    fi
  done
}

# Sends one number to Grafana: report NAME UNIT NUMBER.
report() {
  wget -q -T 5 -O /dev/null --header 'Content-Type: application/json' --post-data \
    '{"resourceMetrics":[{"resource":{"attributes":[{"key":"service.name","value":{"stringValue":"unshaken-backup"}}]},"scopeMetrics":[{"metrics":[{"name":"'"$1"'","unit":"'"$2"'","gauge":{"dataPoints":[{"timeUnixNano":"'"$(date +%s)"'000000000","asInt":"'"$3"'"}]}}]}]}]}' \
    http://alloy:4318/v1/metrics || say "could not send $1 to Grafana"
}

# No number at all also means trouble.
report_database() {
  if numbers=$(psql -At -F ' ' -c "SELECT pg_database_size(current_database()), count(*) - 1
      FROM pg_stat_activity WHERE datname = current_database()"); then
    report unshaken.database.size By "${numbers% *}"
    report unshaken.database.connections '' "${numbers#* }"
  else
    say "the database does not answer"
  fi
}

check_backup() {
  if ! all=$(copies); then
    say "backup storage does not answer"
    return
  fi
  now=$(date +%s)
  last_night=$((now - (now - NIGHT) % DAY))
  newest=$(newest_of "$all")
  if [ -z "$newest" ] || [ "$(made_at "$newest")" -lt "$last_night" ]; then
    if make_copy; then
      newest=$name
      remove_old || say "could not remove old backups"
    fi
  fi
  if [ -n "$newest" ]; then report unshaken.backup.age s $(($(date +%s) - $(made_at "$newest"))); fi
}

# Reports the database every minute, and looks at the backups every 15 minutes.
# So a night missed by a restart or an error is made up soon after.
nightly() {
  rm -f /tmp/tmp.*   # left by a sudden stop
  round=0
  while true; do
    report_database
    if [ $((round % ${BACKUP_EVERY:-15})) = 0 ]; then check_backup; fi
    round=$((round + 1))
    # In the background, so the part stops at once when asked.
    sleep "${ROUND_SECONDS:-60}" &
    wait $!
  done
}

# Always makes a new database, so it can't change the one in use.
restore() {
  all=$(copies) || return 1
  name=${1:-$(newest_of "$all")}
  case $name in
    unshaken-????????T??????Z.dump) ;;
    *) say "no such backup. See: backup list"; return 1 ;;
  esac
  target="restored_$(date -u +%Y%m%d_%H%M%S)"
  file=$(mktemp)
  if ! rclone copyto "$STORE/$name" "$file"; then
    rm -f "$file"
    say "restore FAILED: could not download $name"
    return 1
  fi
  createdb "$target"
  # The app's login may not exist on a new server. scripts/app-login.sql adds it and its rights.
  if pg_restore --exit-on-error --single-transaction --no-owner --no-acl --dbname="$target" "$file"; then
    rm -f "$file"
    say "restored $name into the new database $target"
  else
    rm -f "$file"
    dropdb "$target"
    say "restore FAILED"
    return 1
  fi
}

case ${1:-} in
  nightly) nightly ;;
  now) make_copy ;;
  list) copies ;;
  restore) restore "${2:-}" ;;
  *) echo "Use: backup now | list | restore [NAME]" >&2; exit 2 ;;
esac
