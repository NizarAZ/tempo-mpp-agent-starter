#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LOG_DIR="$ROOT_DIR/logs"
LOG_FILE="$LOG_DIR/daily_services.log"
TZ_NAME="${TEMPO_AGENT_TIMEZONE:-Africa/Casablanca}"
WALLET_ADDRESS="${TEMPO_DAILY_WALLET_ADDRESS:-0x370bb4b5cc3b2f75aa97636ce9db9325b7177564}"
TEMPO_BIN="${TEMPO_BIN:-$HOME/.tempo/bin/tempo}"
FORCED_SERVICE="${TEMPO_DAILY_SERVICE_FORCE:-}"
MAX_COST_USDC="0.10"

mkdir -p "$LOG_DIR"

service_index="$(
  python3 - "$TZ_NAME" <<'PY'
from datetime import datetime
import sys
import zoneinfo

tz = zoneinfo.ZoneInfo(sys.argv[1])
print(datetime.now(tz).date().toordinal() % 3)
PY
)"

selected_service="${FORCED_SERVICE}"
if [[ -z "$selected_service" ]]; then
  case "$service_index" in
    0) selected_service="exa_search" ;;
    1) selected_service="allium_wallet_balances" ;;
    2) selected_service="parallel_search" ;;
    *)
      echo "unexpected service index: $service_index" >&2
      exit 1
      ;;
  esac
fi

case "$selected_service" in
  exa_search)
    service_name="exa_search"
    service_url="https://exa.mpp.tempo.xyz/search"
    service_query="Tempo MPP ecosystem news"
    payload="$(printf '{"query":"%s","numResults":3}' "$service_query")"
    use_json=1
    ;;
  allium_wallet_balances)
    service_name="allium_wallet_balances"
    service_url="https://agents.allium.so/api/v1/developer/wallet/balances"
    service_query="wallet=${WALLET_ADDRESS}"
    payload="$(printf '[{"chain":"ethereum","address":"%s"}]' "$WALLET_ADDRESS")"
    use_json=1
    ;;
  parallel_search)
    service_name="parallel_search"
    service_url="https://parallelmpp.dev/api/search"
    service_query="MPP agent use cases 2026"
    payload="$(printf '{"query":"%s"}' "$service_query")"
    use_json=1
    ;;
  *)
    echo "unexpected service name: $selected_service" >&2
    exit 1
    ;;
esac

run_tempo_request() {
  local mode="$1"
  local -a cmd=("$TEMPO_BIN" request "$service_url" -X POST)
  if [[ "$use_json" -eq 1 ]]; then
    cmd+=(--json "$payload")
  else
    cmd+=(-H "Content-Type: application/json" -d "$payload")
  fi
  if [[ "$mode" == "dry-run" ]]; then
    cmd+=(--dry-run -v)
  fi
  "${cmd[@]}"
}

dry_run_output="$(run_tempo_request "dry-run" 2>&1)"
dry_cost="$(
  printf '%s\n' "$dry_run_output" |
    python3 -c 'import re, sys; text = sys.stdin.read(); match = re.search(r"amount=([0-9]+(?:\.[0-9]+)?)\s+USDC(?:\.e)?", text); print(match.group(1) if match else "")'
)"

if [[ -z "$dry_cost" ]]; then
  echo "failed to parse dry-run cost" >&2
  printf '%s\n' "$dry_run_output" >&2
  exit 1
fi

cost_ok="$(
  python3 - "$dry_cost" "$MAX_COST_USDC" <<'PY'
import sys

cost = float(sys.argv[1])
limit = float(sys.argv[2])
print("1" if cost < limit else "0")
PY
)"

if [[ "$cost_ok" != "1" ]]; then
  echo "dry-run cost $dry_cost exceeds per-call limit $MAX_COST_USDC" >&2
  exit 1
fi

response_body="$(run_tempo_request "live" 2>&1)"
summary="$(
  printf '%s\n' "$response_body" |
    python3 -c 'import json, re, sys; text = sys.stdin.read().strip(); summary = text
try:
    parsed = json.loads(text)
    if isinstance(parsed, dict):
        for key in ("answer", "summary", "message", "result"):
            value = parsed.get(key)
            if isinstance(value, str) and value.strip():
                summary = value
                break
        else:
            summary = json.dumps(parsed, separators=(",", ":"))
    else:
        summary = json.dumps(parsed, separators=(",", ":"))
except Exception:
    pass
summary = re.sub(r"\s+", " ", summary).strip()
print(summary[:500])'
)"

timestamp="$(
  python3 - "$TZ_NAME" <<'PY'
from datetime import datetime
import sys
import zoneinfo

tz = zoneinfo.ZoneInfo(sys.argv[1])
print(datetime.now(tz).isoformat(timespec="seconds"))
PY
)"

python3 - "$LOG_FILE" "$timestamp" "$service_name" "$service_query" "$dry_cost" "$summary" <<'PY'
import csv
import os
import sys

path, timestamp, service, query, cost, summary = sys.argv[1:]
exists = os.path.exists(path)
with open(path, "a", newline="", encoding="utf-8") as handle:
    writer = csv.writer(handle)
    if not exists:
        writer.writerow(["timestamp", "service", "query", "cost", "result_summary"])
    writer.writerow([timestamp, service, query, cost, summary])
PY

printf 'service=%s\n' "$service_name"
printf 'cost=%s\n' "$dry_cost"
printf 'summary=%s\n' "$summary"
