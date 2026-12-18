#!/usr/bin/env sh
# Run the supplied Postman collections against a running Alarm API simulator
# with newman, the official Postman command line runner.
#
# Usage: scripts/run_postman.sh [BASE_URL]
#   BASE_URL  where the simulator listens; default http://127.0.0.1:8000
#
# Start the simulator first, for example: python -m alarm_simulator
# Needs Node.js; newman is fetched by npx on first use.
# Exits non-zero if any request or assertion of any collection fails.

set -eu

BASE_URL="${1:-http://127.0.0.1:8000}"
REPOSITORY_ROOT="$(cd "$(dirname "$0")/.." && pwd)"

status=0
for collection in \
    "postman/Alarm-API-Simulator.postman_collection.json" \
    "postman/scenarios/Alarm-API-Scenarios.postman_collection.json" \
    "postman/chaining/Alarm-API-Chaining.postman_collection.json"
do
    echo "==> ${collection} against ${BASE_URL}"
    npx --yes newman run "${REPOSITORY_ROOT}/${collection}" \
        --env-var "baseUrl=${BASE_URL}" || status=1
done

exit "${status}"
