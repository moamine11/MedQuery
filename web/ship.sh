#!/bin/sh
# Copies Dalil to a server and (re)starts it.
# Usage: DOMAIN=dalil.example.org ./ship.sh user@server
set -e
HOST=${1:?usage: DOMAIN=dalil.example.org ./ship.sh user@server}
: "${DOMAIN:?set DOMAIN to the public hostname}"
cd "$(dirname "$0")"
rsync -az --delete --chmod=Da+rx,Fa+r --exclude node_modules --exclude .claude --exclude .env ./ "$HOST:/opt/dalil/"
ssh "$HOST" "cd /opt/dalil && DOMAIN='$DOMAIN' docker compose up -d --build && DOMAIN='$DOMAIN' docker compose ps"
