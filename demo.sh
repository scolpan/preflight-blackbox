#!/usr/bin/env bash
# Preflight Receipts demo: init a test agent, record 3 actions, verify, print head.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKDIR="$(mktemp -d "$SCRIPT_DIR/.demo.XXXXXX")"
trap 'rm -rf "$WORKDIR"' EXIT
cd "$WORKDIR"

AGENT="demo-agent"
receipts() { python3 "$SCRIPT_DIR/receipts.py" "$@"; }

echo "== init =="
receipts init "$AGENT"

echo
echo "== record (3 actions) =="
printf '%s' '{"order_id": 42, "amount": "0.05 ETH"}' > order.json
receipts record "$AGENT" \
  --action tool_call \
  --target "https://api.example.com/v1/orders" \
  --input order.json \
  --result '{"status":"ok"}'
receipts record "$AGENT" \
  --action file_write \
  --target "/var/reports/daily.csv" \
  --input "date,count
2026-12-26,17" \
  --result "wrote 2 rows"
receipts record "$AGENT" \
  --action send_email \
  --target "ops@example.com" \
  --input "Subject: daily report" \
  --result '{"message_id":"<msg-001@example.com>"}'

echo
echo "== verify =="
receipts verify "$AGENT"

echo
echo "== head =="
receipts head "$AGENT"
