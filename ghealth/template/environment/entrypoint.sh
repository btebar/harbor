#!/usr/bin/env bash
set -euo pipefail

# Start the mock Health API in the background. In this mock-only stage the agent
# queries it directly over HTTP (there is no real ghealth binary in the image).
python3 /opt/mock_health_api.py &

# Wait until it accepts connections before handing control back to Harbor. A Harbor
# healthcheck (see task.toml) also gates agent setup on this, but blocking here keeps
# the container from racing ahead if the healthcheck is disabled.
for _ in $(seq 1 40); do
  if curl -s --max-time 1 "localhost:${PORT:-8080}/status" >/dev/null 2>&1; then
    break
  fi
  sleep 0.25
done

exec "$@"
