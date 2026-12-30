#!/usr/bin/env bash
# SessionStart hook: verify the ledger immediately on session start.
# Any tampering is caught here, not hours later. Fail-silent.
cd /home/ubuntu/Projects/preflight-blackbox/live 2>/dev/null || exit 0
python3 ../receipts.py verify claude-code >/dev/null 2>&1
exit 0
