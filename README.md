# Preflight Blackbox — the flight recorder for AI agents

**Facts, not verdicts: signed, chained, anchorable records of what an agent did.**

Agents are about to run companies, spend money, and move assets. When something
goes wrong, the question everyone asks is the same: *what did the agent actually
do?* Preflight Blackbox answers it with an append-only, hash-chained ledger —
metadata public, payloads private, every record verifiable, the whole history
anchorable in a single 64-character hash.

This is the reference implementation of [SPEC.md](SPEC.md) (Agent Action Receipt
Format v1): one CLI, one canonical serialization, one hash chain. It records
what happened; it does not judge what should have happened.

## Why receipts

- **Tamper-evident** — every receipt hashes the previous one. Change any record
  and `verify` fails at exactly that line.
- **Private by design** — the ledger stores `input_hash` and `result_hash`,
  never payload content. Show the metadata to anyone; reveal a payload only
  when challenged.
- **Anchorable** — `head` prints the single hash that commits the entire
  history. Post it on-chain, in a report, or in a tweet, and the trail is
  frozen forever.
- **Zero dependencies** — one file, Python 3 stdlib only. No pip, no network,
  no chain. Runs anywhere, archives forever.
- **Language-agnostic** — the format is plain JSONL. Any stack can write and
  verify it (see SPEC.md).

## Install

```
git clone https://github.com/scolpan/preflight-blackbox
python3 receipts.py --help
```

Nothing else. `receipts.py` is a single file that runs on Python 3 with the
standard library only.

## Usage

```bash
# 1. Start a chain: empty ledger + chain head (seq 0, prev = 32 zero bytes).
python3 receipts.py init my-agent

# 2. Record actions. Each receipt links to the previous one by hash.
python3 receipts.py record my-agent \
  --action tool_call \
  --target "https://api.example.com/v1/orders" \
  --input '{"order_id": 42}' \
  --result '{"status": "ok"}'

# 3. Verify the chain. Tamper with anything and this fails at that record.
python3 receipts.py verify my-agent

# 4. Read it back, human-style (optional AI descriptions in a sidecar):
python3 receipts.py show my-agent --described

# 5. Anchor it to Bitcoin — one command, free, no wallet:
python3 receipts.py anchor my-agent
#   Everything about anchoring, explained in plain language:
#   docs/ANCHORING.md
```

Run `bash demo.sh` for a full end-to-end demo (init → record → tamper → verify
→ anchor) in a temp directory.

## Log every action of your own agent — the Claude Code hook

`hook_receipt.py` is a ready-made **PostToolUse hook** for Claude Code: every
tool call your session makes (Bash, Edit, Write, Read, everything) becomes a
receipt in a live ledger — your agent's flight recorder, recording itself.

```bash
# 1. Initialize the live ledger
mkdir -p ~/preflight-live && cd ~/preflight-live
python3 /path/to/receipts.py init claude-code

# 2. Add to ~/.claude/settings.json
{
  "hooks": {
    "PostToolUse": [{
      "matcher": "*",
      "hooks": [{
        "type": "command",
        "command": "python3 /path/to/hook_receipt.py",
        "timeout": 20
      }]
    }]
  }
}
```

Then open `/hooks` once (or restart), and every tool call lands in the ledger.
The hook is fail-silent by design: a logger must never break the tools it logs.
Note: the hook writes to `live/` next to `hook_receipt.py` — keep that
directory out of version control; it is your session data.

`hook_anchor.sh` is a matching **Stop hook** (install the same way, on the
`Stop` event): it anchors the ledger to Bitcoin automatically whenever Claude
stops — throttled to at most once per 6 hours, so calendar operators are never
spammed, and a power outage can cost you no more than 6 hours of unwitnessed
history.

## The format (one minute version)

Each ledger line is one canonical JSON record:

```json
{"v":1,"agent_id":"my-agent","seq":0,"prev":"00…00","ts":1798665718,
 "action":"tool_call","target":"…","input_hash":"…","result_hash":"…"}
```

`prev` = SHA-256 of the previous record's canonical serialization. Optional
ECDSA (P-256) `key`/`sig` fields make receipts attributable to a keypair.
Full details, exact canonicalization, and the anchoring story: [SPEC.md](SPEC.md).

## Why Bitcoin (and not a repo or a file)

A witness must be somewhere the anchorer can't silently rewrite. A git repo you
control fails that test — history can be force-pushed. A local file fails it
too. Bitcoin is the strongest witness ordinary people can reach: public,
timestamped, and nobody — including you — can edit it after the fact. The local
file still gets saved on every anchor as an offline fallback, but it is not the
witness; Bitcoin is.

## Honesty notes

- The hook logs **actions**, not reasoning — the thinking layer stays in the
  harness.
- Signing is optional and disabled by default (no crypto dependency in the
  stdlib build). Enable `--key` where ECDSA is available.
- This records what an agent's harness executed. A self-reporting agent can
  lie; the strongest capture is a gateway in front of the tools. See the
  roadmap.

## Roadmap

- [ ] ECDSA signing mode without extra dependencies
- [ ] MCP server adapter (any MCP client can `record` explicitly)
- [ ] Node.js reference implementation of the format
- [ ] Gateway mode: sit in front of any agent's tool execution, log everything
- [ ] Anchoring helpers (one command to publish the head hash)

## License

MIT.
