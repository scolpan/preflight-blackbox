#!/usr/bin/env python3
# describe.py — human-readable descriptions for a Preflight ledger (sidecar).
# The receipt FORMAT is frozen; descriptions live in <agent>.described.jsonl
# keyed by seq. Flow: `--emit` prints the raw rows for a model to describe,
# `--apply <file>` merges lines "seq<TAB>text" into the sidecar.
import json
import os
import sys

LEDGER_DIR = "/home/ubuntu/Projects/preflight-blackbox/live"

def ledger(agent):
    return os.path.join(LEDGER_DIR, agent + ".ledger.jsonl")

def sidecar(agent):
    return os.path.join(LEDGER_DIR, agent + ".described.jsonl")

def rows(agent):
    out = []
    for line in open(ledger(agent)):
        line = line.strip()
        if not line:
            continue
        r = json.loads(line)
        out.append((r["seq"], r["action"], r["target"]))
    return out

def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    mode, agent = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "claude-code"
    if mode == "--emit":
        for seq, a, t in rows(agent):
            print(f"{seq}\t{a}\t{t[:160]}")
        return 0
    if mode == "--apply" and len(sys.argv) > 3:
        desc = {}
        for line in open(sys.argv[3]):
            line = line.strip()
            if not line or "\t" not in line:
                continue
            s, t = line.split("\t", 1)
            desc[int(s)] = t
        with open(sidecar(agent), "w") as f:
            for seq, _, _ in rows(agent):
                f.write(json.dumps({"seq": seq, "desc": desc.get(seq, "")}) + "\n")
        print(f"sidecar written: {sidecar(agent)} ({len(desc)} descriptions)")
        return 0
    print("usage: describe.py --emit <agent> | --apply <agent> <file>")
    return 1

if __name__ == "__main__":
    sys.exit(main())
