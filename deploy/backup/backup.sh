#!/bin/sh
# Copies the database to private storage every night, and brings a copy back.
#   backup now               make a copy now
#   backup list              show the copies
#   backup restore [NAME]    put a copy (the newest, or NAME) into a new database
set -eu
umask 077

STORE="store:${BACKUP_BUCKET:?Set BACKUP_BUCKET}/database"
KEEP_DAYS=14
NIGHT=$((9 * 3600))   # 09:00 UTC, which is 1 or 2 at night in Oregon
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

# Tells Grafana how old the newest copy is. No number at all also means trouble.
report_age() {
  wget -q -T 5 -O /dev/null --header 'Content-Type: application/json' --post-data \
    '{"resourceMetrics":[{"resource":{"attributes":[{"key":"service.name","value":{"stringValue":"unshaken-backup"}}]},"scopeMetrics":[{"metrics":[{"name":"unshaken.backup.age","unit":"s","gauge":{"dataPoints":[{"timeUnixNano":"'"$(date +%s)"'000000000","asInt":"'"$1"'"}]}}]}]}]}' \
    http://alloy:4318/v1/metrics || say "could not tell Grafana the backup's age"
}

# Looks every 15 minutes, so a night missed by a restart or an error is made up soon after.
nightly() {
  rm -f /tmp/tmp.*   # left by a sudden stop
  while true; do
    if all=$(copies); then
      now=$(date +%s)
      last_night=$((now - (now - NIGHT) % DAY))
      newest=$(newest_of "$all")
      if [ -z "$newest" ] || [ "$(made_at "$newest")" -lt "$last_night" ]; then
        if make_copy; then
          newest=$name
          remove_old || say "could not remove old backups"
        fi
      fi
      if [ -n "$newest" ]; then report_age $(($(date +%s) - $(made_at "$newest"))); fi
    else
      say "backup storage does not answer"
    fi
    # In the background, so the part stops at once when asked.
    sleep "${BACKUP_CHECK_SECONDS:-900}" &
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
