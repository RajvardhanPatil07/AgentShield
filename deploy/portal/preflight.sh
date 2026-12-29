#!/bin/sh
# Local-only. Never invoke a remote migration, push or Pages publish.
set -eu
cd "$(dirname "$0")/../.."
sh deploy/portal/build.sh
npx --no-install astryx doctor --built deploy/portal/dist
python -m scripts.release smoke --output deploy/portal/public
sh supabase/tests/local.sh
port="${PORTAL_TEST_PORT:-18791}"
base="http://127.0.0.1:$port"
if curl -s -o /dev/null "$base/"; then echo "Port $port already in use" >&2; exit 1; fi
log=$(mktemp)
(cd deploy/portal && exec node ../../node_modules/wrangler/wrangler-dist/cli.js pages dev dist --ip 127.0.0.1 --port "$port") >"$log" 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null || true; rm -f "$log"' EXIT
for i in $(seq 1 45); do
  if curl -fs -o /dev/null "$base/release.json"; then break; fi
  if ! kill -0 "$pid" 2>/dev/null; then cat "$log"; exit 1; fi
  sleep 1
done
python deploy/portal/check.py "$base"
python deploy/portal/probe.py "$base"
