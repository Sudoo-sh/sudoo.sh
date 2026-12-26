#!/bin/sh
# Checks of the web service (Caddyfile), run while its image is built (Dockerfile): the app's files, and what it passes
# on to the backend, for which a listener stands in here.
set -eu
export PANEL_PORT=9000 API_PORT=9002 EVENTS_PORT=9001 EXPOSURE=direct
at=http://127.0.0.1:9000
/entrypoint.sh >/tmp/web.log 2>&1 &
web=$!
tries=0
until wget -q -O /dev/null "$at/"; do
  tries=$((tries + 1))
  if [ "$tries" -gt 30 ]; then cat /tmp/web.log; exit 1; fi
  sleep 1
done

# answer <path> <status> <Cache-Control>
answer() {
  got=$({ printf 'GET %s HTTP/1.1\r\nHost: panel\r\nConnection: close\r\n\r\n' "$1"; sleep 1; } |
    nc 127.0.0.1 9000 | sed '/^\r*$/q')
  for wanted in "HTTP/1.1 $2" "Cache-Control: $3" "X-Content-Type-Options: nosniff"; do
    if ! echo "$got" | grep -qF "$wanted"; then echo "$1: no \"$wanted\" in: $got"; exit 1; fi
  done
}
asset=$(cd /srv && find assets -name '*.js' | head -n 1)
answer / 200 no-cache
answer /projects/shop 200 no-cache
answer "/$asset" 200 "public, max-age=31536000, immutable"
answer /assets/gone.js 404 no-store

# a request reaches the backend when all of it is here, with the address this service listens on
sleep 9 | nc -l -p 9002 >/tmp/passed & # (it says nothing, and stays)
{
  printf 'POST /api/v1/x HTTP/1.1\r\nHost: panel\r\nX-Sudoo-Listen: 0.0.0.0\r\nContent-Length: 10\r\n\r\n12345'
  sleep 3
  printf '67890'
  sleep 2
} | nc 127.0.0.1 9000 >/dev/null &
sleep 2
if [ -s /tmp/passed ]; then echo "part of a request was passed on:"; cat /tmp/passed; exit 1; fi
sleep 3
for wanted in "X-Sudoo-Listen: 127.0.0.1" 1234567890; do
  if ! grep -qF "$wanted" /tmp/passed; then echo "no \"$wanted\" in what was passed on:"; cat /tmp/passed; exit 1; fi
done
if grep -qF 0.0.0.0 /tmp/passed; then echo "a visitor's X-Sudoo-Listen was passed on"; exit 1; fi
kill "$web"
echo "the web service answers as it should"
