# Anchoring — the simple version

Preflight Blackbox records what an AI agent did. **Anchoring** is the step that
makes those records impossible to fake — by stamping them into Bitcoin.

This page explains the whole thing in plain language: what anchoring is, what
Bitcoin has to do with it, what happens automatically, and what each command
does.

---

## The problem anchoring solves

Your ledger (the list of receipts) lives on your machine. That's fine for
*reading* — but not for *proving*.

Imagine someone edits the ledger: changes an action, deletes a record, then
recomputes all the hashes so the chain looks perfect. On your machine alone,
nobody could ever tell. The file would verify fine — because the only copy
anyone can see is the edited one.

Anchoring fixes this by writing a single 64-character hash — the **head**,
which commits the *entire* history — somewhere that **cannot be edited by
anyone, including you**: Bitcoin.

From that moment on, the question changes from *"do I trust this file?"* to
*"does this file match the hash that was stamped into Bitcoin on that date?"*
Matching = the history is exactly what it was. Not matching = someone tampered.

---

## What Bitcoin actually does (no, your data doesn't go on Bitcoin)

1. Your head hash is sent to **calendar servers** — public services run by the
   OpenTimestamps project.
2. The calendars collect **thousands of hashes** from people all over the
   world, combine them into a **Merkle tree**, and put only the tree's *root*
   into **one Bitcoin transaction**.
3. You receive a small file — the **`.ots` receipt** — containing the path from
   your hash up to that root, plus the calendar's raw transaction.
4. Once the transaction is confirmed in a block, the receipt becomes a
   **self-contained proof**: anyone, anywhere, can confirm that transaction in
   a real Bitcoin block and check that it commits your hash.

The unforgeable ingredient is Bitcoin's **proof-of-work**: faking the
timestamp would mean re-mining Bitcoin's history, which nobody can do.

**Cost: zero. You need no Bitcoin, no wallet, no account.** The calendars pay
the transaction fees by aggregating everyone's hashes into one.

---

## The three layers (what protects what)

| Layer | What it does | What it stops |
|---|---|---|
| **The chain** | Every receipt links to the previous one by hash | Any single edit — `verify` points at the exact line |
| **The local copy** | The ledger file itself, saved on every action | Data loss — a crash loses nothing |
| **The anchor** | The head hash, stamped into Bitcoin | Whole-history forgery — rewriting *everything* to a new, self-consistent fake |

Layers 1 and 2 are instant and free. Layer 3 is the one that needs time
(Bitcoin's rhythm) — which is why it's automated.

---

## What happens automatically (the three hooks)

| Hook | When | What it does |
|---|---|---|
| `hook_receipt.py` | After every tool call | Appends the next receipt to the ledger |
| `hook_session_start.sh` | When a session starts | Runs `verify` — tampering is caught immediately |
| `hook_anchor.sh` | When Claude stops (every turn end) | Stamps the head to Bitcoin — **only if there are new receipts** and at most every 15 minutes |

So in daily use, you do nothing: records append themselves, the chain checks
itself at session start, and Bitcoin stamps happen in the background. A power
outage can lose at most a few minutes of unwitnessed history — and even those
records are safe on disk, just not yet stamped.

---

## The full lifecycle, step by step

1. **You work with your agent as normal.** Nothing changes day to day.
2. **Every tool action becomes a receipt line** in the ledger: what was
   called, when, and the hashes of its inputs and outputs (never the content).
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
   Your stamp is now physically on the strongest chain there is. (Observed:
   5–11 hours for the three default calendars on a typical day.)
7. **Anyone can verify, node-free** — `btc_verify.py <receipt>.ots`: it walks
   the receipt's hash path, confirms the calendar's transaction in a Bitcoin
   block via **two independent public explorers**, and checks that the
   transaction's OP_RETURN commits a digest from your receipt's own chain.
   No bitcoind, no RPC, no account — one command prints `BITCOIN-VERIFIED`.
8. **The result:** proof that your ledger existed, exactly as it is, *before*
   that block's timestamp. Unforgeable — faking it would mean rewriting
   Bitcoin's history, which nobody can do.

---

## The exact commands

```bash
# Anchor now (manual — the hooks do this automatically)
python3 receipts.py anchor my-agent

# Check the status of a stamp
ots info anchors/<agent>-<date>.txt.ots

# Verify against Bitcoin, node-free, once the calendar cycle completes
# (a few hours after stamping; add --wait to retry every 5 min for 6 hours)
python3 btc_verify.py anchors/<agent>-<date>.txt.ots

# The receipt is now self-contained proof — keep the .ots file forever,
# and the original .txt it anchors.
```

---

## The tool handles the timing for you

The calendar cycle takes a few hours (stamp → aggregation → Bitcoin
transaction → mined block). `btc_verify.py <receipt>.ots --wait` checks every
5 minutes and prints `BITCOIN-VERIFIED` as soon as the proof is on-chain —
up to 6 hours — then exits. You never need to know the calendar's schedule;
run it with `--wait` and walk away.

---

## A real example (our own live ledger)

The repository's own agent ledger is anchored this way in production. Here is
one stamp, end to end, with the real numbers:

| Step | What | Real value |
|---|---|---|
| Stamp | `anchors/lifecycle-20261231-112525.txt` stamped | 2026-12-31 11:25 UTC |
| Calendar 1 | tx `d5553ae6…` in block **982484** | 2026-12-31 16:38:04 UTC — OP_RETURN commits `a8bbbf3b…` |
| Calendar 2 | tx `87b4f0f9…` in block **982512** | 2026-12-31 20:53:34 UTC — OP_RETURN commits `de61150b…` |
| Calendar 3 | tx `5b26b1d8…` in block **982525** | 2026-12-31 22:39:46 UTC — OP_RETURN commits `ea04893d…` |
| Verdict | `btc_verify.py` — two independent explorers agree on all three | **BITCOIN-VERIFIED** — attested before 2026-12-31 16:38:04 UTC |

That's the full cycle: stamped at 11:25, on-chain at 16:38, verifiable any
time after. (As of this writing, 25 of the ledger's 32 stamps have completed
the cycle and all 25 verify; the rest were stamped within the last hour and
are still in the pipeline — exactly as designed.)

The receipts themselves are session data and stay local, but everything above
is public Bitcoin history: look up any of the transactions on blockstream.info,
or run the same cycle yourself with the commands in this page.

---

## Honest limits (read this part)

- **You're trusting the calendars** — they promise not to backdate your hash.
  Using several at once (the tool does) reduces that trust. The extreme
  alternative is paying for your own Bitcoin transaction — supported by any
  wallet, not needed for ordinary use.
- **The window between stamps** — records written *after* the last stamp
  aren't Bitcoin-sealed until the next one. The hook keeps this to minutes.
- **The local file is not the witness** — it's your copy of the history.
  Bitcoin is the witness. That's also why a git repo or a local backup is
  *not* an anchor: things you control can be edited by you.
- **Verification is forever** — the `.ots` receipt is valid years from now:
  the proof lives in Bitcoin's public history, which nobody can delete. Keep
  the receipts somewhere safe; they are the proof.

---

## FAQ

**Do I need Bitcoin?** No. No wallet, no coins, no fees.

**Do I need to run a Bitcoin node (bitcoind)?** No — and no RPC either.
`btc_verify.py <receipt>.ots` is the node-free check: it confirms the
calendar's transaction is in a real Bitcoin block via two independent public
explorers (blockstream.info and mempool.space) that must agree, and checks
that the transaction's OP_RETURN commits a digest from your receipt's own
hash chain. One command prints `BITCOIN-VERIFIED`. (It uses the opentimestamps
library for the one parsing step — `pip install opentimestamps-client`.)
Nothing in the whole pipeline ever needs a local node, a wallet, or an
account.

**What if the calendars all disappear one day?** Receipts whose cycle
completed stay verifiable against Bitcoin itself — the proof is the calendar's
transaction sitting in its block, and that stays on-chain forever. (Stamps
still in the pipeline would be lost — another reason the hook stamps often.)

**Why not anchor to a normal database or a git repo?** Because those live on
machines people control. A witness must be somewhere nobody can silently edit.
Bitcoin is the strongest such place ordinary people can reach for free.

**Is a 15-minute window safe?** For the Blackbox's job — proving what an agent
did — yes: the realistic threat is history editing, and minutes-old history
gets sealed before anyone could cover it up. If you need second-level sealing,
you need your own on-chain transaction; that's a future option, not a
requirement.

**Does anchoring slow anything down?** No — the hooks are silent, throttled,
and fail without consequence.
