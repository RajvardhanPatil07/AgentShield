#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ -x ./bin/agentshield ]; then
  app=./bin/agentshield
else
  cargo build --release --locked -p agentshield-app
  app=target/release/agentshield
fi
"$app" check evidence
exec "$app" open
