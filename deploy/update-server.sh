#!/bin/bash
# The update button runs this on the live server: update-server.sh VERSION APPROVED_CHANGES
# GitHub's log is public, so only our own short messages go there. The full log stays on the server.
set -euo pipefail

stop() { echo "STOPPED: $*"; exit 1; }

# A function, so bash has read the whole file before the first command runs.
main() {
  local version=$1 approved=$2 log=$HOME/.unshaken/last-update.log setup
  cd "$HOME/unshaken" || stop "The app's folder is not on the server."
  exec 9>"$HOME/.unshaken/update.lock"
  flock -n 9 || stop "Another update is still running on the server."

  : >"$log"
  chmod 600 "$log"
  if [ -n "$(git status --porcelain --untracked-files=no)" ]; then stop "Somebody changed the app's files on the server by hand."; fi
  git fetch origin main >>"$log" 2>&1 || stop "The server could not get the new version from GitHub."
  git checkout main >>"$log" 2>&1 || stop "The server could not switch to main."
  git merge --ff-only "$version" >>"$log" 2>&1 || stop "The server's code does not lead to this version."
  if [ "$(git rev-parse HEAD)" != "$version" ]; then stop "The server already has newer code than this version."; fi

  # It writes to a file, so it finishes even if the connection to GitHub breaks.
  USC_BUTTON=yes USC_APPROVED_CHANGES=$approved UNSHAKEN_VERSION=$version bash deploy/setup.sh >>"$log" 2>&1 </dev/null &
  setup=$!
  tail -n +1 -f --pid="$setup" "$log" |
    grep --line-buffered -E '^(== [1-6] of 6  |STOPPED: |PROBLEM: |Making a backup before|The backup storage answers)' || true
  wait "$setup"
}

main "$@" </dev/null
