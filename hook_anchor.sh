#!/usr/bin/env bash
# Stop hook: anchor the live ledger to Bitcoin — at most every 6 hours.
# Fail-silent by design: a logger/anchor must never break the session.
set -uo pipefail
DIR=/home/ubuntu/Projects/preflight-blackbox
ANCHORS="$DIR/anchors"
mkdir -p "$ANCHORS"
LAST=$(grep -oE '"ts":[0-9]+' "$ANCHORS/anchors.jsonl" 2>/dev/null | tail -1 | grep -oE '[0-9]+')
NOW=$(date +%s)
if [ -n "${LAST:-}" ] && [ $((NOW - LAST)) -lt 900 ]; then
  exit 0  # anchored within 15 minutes — skip
fi
# skip if no new receipts since the last anchor
LASTSEQ=$(grep -oE '"seq":[0-9]+' "$ANCHORS/anchors.jsonl" 2>/dev/null | tail -1 | grep -oE '[0-9]+')
CURSEQ=$(grep -oE '"seq":[0-9]+' "$DIR/live/claude-code.ledger.jsonl" 2>/dev/null | tail -1 | grep -oE '[0-9]+')
if [ -n "${LASTSEQ:-}" ] && [ -n "${CURSEQ:-}" ] && [ "$CURSEQ" -le "$LASTSEQ" ]; then
  exit 0  # nothing new to anchor
fi
cd "$DIR/live" && python3 ../receipts.py anchor claude-code >/dev/null 2>&1
exit 0
