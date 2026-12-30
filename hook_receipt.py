#!/usr/bin/env python3
# hook_receipt.py — Claude Code PostToolUse hook: append a signed, hash-chained
# receipt for every tool call this session makes, into the live Preflight
# ledger. A logger must never break the tools it logs: every failure path
# exits 0 silently. Stdlib-only. Reads the hook payload on stdin.
import json
import os
import subprocess
import sys
import tempfile

R = "/home/ubuntu/Projects/preflight-receipts"
LIVE = os.path.join(R, "live")
RECEIPTS = os.path.join(R, "receipts.py")
AGENT = "claude-code"

def target_of(ti):
    if isinstance(ti, dict):
        for k in ("file_path", "command", "url", "notebook_path", "path", "query"):
            v = ti.get(k)
            if isinstance(v, str) and v:
                return " ".join(v.split())[:200]
    return "-"

def main():
    try:
        d = json.load(sys.stdin)
    except Exception:
        sys.exit(0)
    tn = str(d.get("tool_name") or "?")[:48]
    ti = d.get("tool_input") or {}
    tr = d.get("tool_response") or {}
    tgt = target_of(ti)
    inp = json.dumps(ti, sort_keys=True, default=str)[:4000]
    res = json.dumps(tr, sort_keys=True, default=str)[:4000]
    ip = rp = None
    try:
        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".in") as f:
            f.write(inp); ip = f.name
        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".out") as f:
            f.write(res); rp = f.name
        os.makedirs(LIVE, exist_ok=True)
        subprocess.run(
            [sys.executable, RECEIPTS, "record", AGENT,
             "--action", tn, "--target", tgt,
             "--input", ip, "--result", rp],
            cwd=LIVE, capture_output=True, timeout=15)
    except Exception:
        pass
    finally:
        for p in (ip, rp):
            if p:
                try: os.unlink(p)
                except OSError: pass
    sys.exit(0)

if __name__ == "__main__":
    main()
