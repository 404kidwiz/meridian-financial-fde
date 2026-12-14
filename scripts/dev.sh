#!/usr/bin/env bash
set -euo pipefail
for port in 5173 8000; do
  if (echo >"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
    echo "Port $port is busy. Stop the previous demo before starting another." >&2
    exit 1
  fi
done
(cd backend && exec .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log) &
api=$!
ui=''
cleanup() {
  if [[ -n "$ui" ]]; then kill "$ui" 2>/dev/null || true; fi
  kill "$api" 2>/dev/null || true
  wait || true
}
trap cleanup EXIT
trap 'exit 0' INT TERM
for i in {1..100}; do
  if curl -fs http://127.0.0.1:8000/api/health >/dev/null; then break; fi
  kill -0 "$api" || exit 1
  sleep .2
done
curl -fs http://127.0.0.1:8000/api/health >/dev/null || exit 1
(cd frontend && exec node node_modules/vite/bin/vite.js) &
ui=$!
while kill -0 "$api" && kill -0 "$ui"; do sleep 1; done
exit 1
