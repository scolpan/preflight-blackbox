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

def canned(action, target):
    base = target.split("/")[-1] if "/" in target else target
    if action in ("Write", "Edit", "NotebookEdit"):
        return "edited " + base
    if action == "Read":
        return "read " + base
    if action == "Bash":
        words = " ".join(target.split())[:70]
        return "ran: " + words
    if action == "WebFetch":
        return "fetched " + target[:60]
    if action == "WebSearch":
        return "searched: " + target[:60]
    return action + " on " + target[:60]

def existing(agent):
    d = {}
    p = sidecar(agent)
    if os.path.exists(p):
        for line in open(p):
            line = line.strip()
            if line:
                r = json.loads(line)
                if r.get("desc"):
                    d[r["seq"]] = r["desc"]
    return d

def main():
    if len(sys.argv) < 2:
        print("usage: describe.py <agent> <file>   (file = seq<TAB>text; AI-written)")
        print("       describe.py <agent> --auto    (rule-based fallback, no AI)")
        return 1
    agent = sys.argv[1]
    if len(sys.argv) == 3 and sys.argv[2] == "--auto":
        desc = existing(agent)
        n = 0
        for seq, a, t in rows(agent):
            if seq not in desc:
                desc[seq] = canned(a, t)
                n += 1
        with open(sidecar(agent), "w") as f:
            for seq, _, _ in rows(agent):
                f.write(json.dumps({"seq": seq, "desc": desc.get(seq, "")}) + "\n")
        print(f"auto-described: {n} new entries (kept existing)")
        return 0
    if len(sys.argv) != 3:
        print("usage: describe.py <agent> <file>   (file = seq<TAB>text; AI-written)")
        return 1
    agent, path = sys.argv[1], sys.argv[2]
    desc = {}
    for line in open(path):
        line = line.strip()
        if not line or "\t" not in line:
            continue
        s, t = line.split("\t", 1)
        desc[int(s)] = t
    with open(sidecar(agent), "w") as f:
        for seq, _, _ in rows(agent):
            f.write(json.dumps({"seq": seq, "desc": desc.get(seq, "")}) + "\n")
    print(f"described: {len(desc)} entries")
    return 0

if __name__ == "__main__":
    sys.exit(main())
