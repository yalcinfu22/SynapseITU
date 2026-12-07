#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 2 ]]; then
  echo "Usage: $0 BACKEND_BASE_URL FRONTEND_BASE_URL" >&2
  exit 2
fi

check_health() {
  local service=$1
  local url=$2
  curl --fail --silent --show-error --connect-timeout 5 --max-time 15 "$url" |
    python3 -c '
import json
import sys

body = json.load(sys.stdin)
if not isinstance(body, dict) or body.get("status") != "ok" or body.get("service") != sys.argv[1]:
    raise SystemExit(f"Invalid {sys.argv[1]} health response")
' "$service"
  printf 'PASS: %s health at %s\n' "$service" "$url"
}

check_health backend "${1%/}/health"
check_health frontend "${2%/}/api/health"
