#!/bin/sh
# Stops the apps' containers from reaching the server itself. Safe to run again.
# deploy/setup.sh installs this. It runs before Docker starts, so no app is ever faster.
set -eu
rules() { iptables -w -t raw "$@"; }

rules -N APPS 2>/dev/null || rules -F APPS
# The address where the server gets its own AWS sign-in.
rules -A APPS -d 169.254.169.254 -j DROP
# The server's own SSH. Apps may still use SSH to other computers.
rules -A APPS -p tcp --dport 22 -m addrtype --dst-type LOCAL -j DROP

# Docker's normal networks. A network with IPv6 or its own bridge name is not covered.
# The owner's SSH comes in another way, so it still works.
for network in br-+ docker0; do
  rules -C PREROUTING -i "$network" -j APPS 2>/dev/null || rules -I PREROUTING -i "$network" -j APPS
done
