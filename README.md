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
```

**Verify a stamp without any Bitcoin node** (compliance tier — one command,
independent explorers, cross-checked):
```bash
python3 btc_verify.py anchors/<agent>-<date>.txt.ots
#   needs the opentimestamps lib only for this one command
#   (pip install opentimestamps-client)
```

**Step 5 explained end to end** — what Bitcoin actually does, the timings,
the commands, and the honest limits: [Anchoring guide](docs/ANCHORING.md)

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

Two more hooks complete the automation (install the same way, on the named
events):

- `hook_anchor.sh` — **Stop**: anchors to Bitcoin automatically whenever Claude
  stops, but only when there are new receipts since the last anchor, and at
  most every 15 minutes. Calendar operators are never spammed; a power outage
  costs at most minutes of unwitnessed history.
- `hook_session_start.sh` — **SessionStart**: runs `verify` immediately, so
  tampering is caught at the first moment of the next session, not hours later.

## The format (one minute version)

Each ledger line is one canonical JSON record:

```json
{"v":1,"agent_id":"my-agent","seq":0,"prev":"00…00","ts":1798665718,
 "action":"tool_call","target":"…","input_hash":"…","result_hash":"…"}
```

`prev` = SHA-256 of the previous record's canonical serialization. Optional
ECDSA (P-256) `key`/`sig` fields make receipts attributable to a keypair.
Full details and exact canonicalization: [SPEC.md](SPEC.md).

## Why Bitcoin (and not a repo or a file)

A witness must be somewhere the anchorer can't silently rewrite. A git repo you
control fails that test — history can be force-pushed. A local file fails it
too. Bitcoin is the strongest witness ordinary people can reach: public,
timestamped, and nobody — including you — can edit it after the fact. The local
file still gets saved on every anchor as an offline fallback, but it is not the
witness; Bitcoin is.

## The full lifecycle, step by step

1. **You work with your agent as normal.** Nothing changes day to day.
2. **Every tool action becomes a receipt line** in the ledger: what was
   called, when, and hashes of the inputs and outputs (never the content).
3. **Each line hashes the one before it** — the chain. Change any line and
   every later hash breaks; `verify` points at the exact record.
4. **When the session stops, the anchor hook stamps the head** — one
   64-character hash that commits the *entire* history — and sends it to
   several public OpenTimestamps calendar servers. (At most every 15 minutes,
   and only when there are new receipts.)
5. **Each calendar batches thousands of stamps** from people all over the
   world into one Merkle tree, and puts only the tree's root into **one
   Bitcoin transaction**.
6. **Within a few hours the transaction is mined** in a real Bitcoin block.
   Your stamp is now physically on the strongest chain there is.
7. **Anyone can verify, node-free** — `btc_verify.py <receipt>.ots`: it
   confirms the calendar's transaction in a Bitcoin block via two independent
   public explorers and checks that its OP_RETURN commits a digest from your
   receipt's own chain. No bitcoind, no RPC, no account — one command prints
   `BITCOIN-VERIFIED`.
8. **The result:** proof that your ledger existed, exactly as it is, *before*
   that block's timestamp. Unforgeable — faking it would mean rewriting
   Bitcoin's history, which nobody can do.

The long version with timings, a real verified example from our own live
ledger, and the honest limits: [Anchoring guide](docs/ANCHORING.md)

## Honesty notes

- The hook logs **actions**, not reasoning — the thinking layer stays in the
  harness.
- Signing is optional and disabled by default (no crypto dependency in the
  stdlib build). Enable `--key` where ECDSA is available.
- This records what an agent's harness executed. A self-reporting agent can
  lie; the strongest capture is a gateway in front of the tools. See the
  roadmap.

## Roadmap

- [x] Human-readable views (`show`, `show --described`) with rule-based fallback
- [x] Bitcoin anchoring: `anchor` command + session-end automation (throttled)
- [x] Node-free Bitcoin verification (`btc_verify.py`, two-explorer cross-check)
- [ ] ECDSA signing mode without extra dependencies
- [ ] MCP server adapter (any MCP client can `record` explicitly)
- [ ] Node.js reference implementation of the format
- [ ] Gateway mode: sit in front of any agent's tool execution, log everything

## License

MIT.
