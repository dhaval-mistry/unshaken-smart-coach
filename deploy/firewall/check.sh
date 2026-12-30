#!/bin/sh
# Tries from each app network what the firewall must stop. deploy/setup.sh runs it too.
set -eu
server=$(hostname -I | cut -d' ' -f1)
[ -n "$server" ] || { echo "PROBLEM: this server's address is unknown."; exit 1; }
networks=$(docker network ls --filter driver=bridge --format '{{.Name}}')
result=0
for network in $networks; do
  # The internet must be open. If it isn't, "closed" would prove nothing.
  seen=$(docker run --rm --network "$network" alpine:3.22 sh -c '
    try() { if nc -z -w 3 "$2" "$3"; then echo "$1 open,"; else echo "$1 closed,"; fi; }
    try internet 1.1.1.1 443; try "server SSH" "$0" 22; try "AWS sign-in" 169.254.169.254 80' "$server" </dev/null) || seen="the check did not run,"
  seen=$(echo "$seen" | xargs)
  if [ "$seen" = "internet open, server SSH closed, AWS sign-in closed," ]; then
    echo "OK $network: ${seen%,}"
  else
    echo "PROBLEM $network: ${seen%,}"
    result=1
  fi
done
exit $result
