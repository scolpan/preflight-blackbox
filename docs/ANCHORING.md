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
   your hash up to that root.
4. Once the transaction is confirmed in a block, the receipt becomes a
   **self-contained proof**: anyone, anywhere, can check that your hash really
   sits inside a specific Bitcoin block at a specific time.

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

## The lifecycle of one stamp (with timings)

```
t=0        you (or the hook) run:  anchor
           → head hash saved to anchors/<agent>-<date>.txt
           → submitted to public calendars
           → receipt saved as anchors/<agent>-<date>.txt.ots

t=0–3h     the calendars wait to batch thousands of hashes,
           then put the tree root into a Bitcoin transaction

t=3–4h     the transaction is mined → "Timestamped by transaction <hash>"
           (this is the point where your stamp is physically on-chain)

t=4–5h     6 confirmations accumulate → the stamp is final

then:      ots upgrade <file>.ots    ← attaches the block proof to the receipt
           ots verify  <file>.ots    ← full Bitcoin-backed verification
```

Until the final step, `ots verify` honestly says **pending**. That's not a
failure — it's the proof pipeline doing its job in real time.

---

## The exact commands

```bash
# Anchor now (manual — the hooks do this automatically)
python3 receipts.py anchor my-agent

# Check the status of a stamp
ots info anchors/<agent>-<date>.txt.ots

# After ~4-5 hours, attach the Bitcoin proof and verify
ots upgrade anchors/<agent>-<date>.txt.ots
ots verify  anchors/<agent>-<date>.txt.ots

# The receipt is now self-contained proof — keep the .ots file forever,
# and the original .txt it anchors.
```

---

## The one timing trap to know

Upgrading a receipt too early — while the calendar transaction still waits for
confirmations — can leave it half-complete: the client receives the transaction
attestation but not the final merkle path, considers the timestamp done, and
never re-polls. The symptom: `btc_verify.py` reports *"Digest does not match
merkleroot"* even though the stamp is on-chain.

The fix is timing, not code: **stamp, then wait for the full calendar cycle
(3–6 hours) before your first `ots upgrade`.** One clean upgrade after the
transaction is confirmed completes the receipt in a single round. If a receipt
is already half-complete, the simplest path is a fresh stamp with patient
timing — the half-complete one still proves submission, just not the full path.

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
- **Verification is forever** — the `.ots` receipt works offline, years from
  now, against the Bitcoin chain. Keep the receipts somewhere safe; they
  are the proof.

---

## FAQ

**Do I need Bitcoin?** No. No wallet, no coins, no fees.

**Do I need to run a Bitcoin node (bitcoind)?** No — and you don't need to
configure any RPC either. `btc_verify.py <receipt>.ots` does the trustless
check for you, node-free: it fetches the block's merkle root from two
independent public explorers (blockstream.info and mempool.space), confirms
they agree, and verifies the receipt's cryptographic path against it — one
command, printed VERIFIED or FAILED. (It uses the opentimestamps library for
the one parsing step; `pip install opentimestamps-client` if missing.) `anchor` and `ots upgrade`
— the steps that create and complete your proof — need nothing but the free
public calendars. Only the optional `ots verify` command prefers a local node,
and only for its strictest trustless check. Without a node you can still verify
the proof two ways: compare the receipt's block data against a public explorer
(like the blockstream.info API), or point `verify` at any public Bitcoin RPC
via a `bitcoin.conf`. In practice most people keep the receipt + upgrade as
their proof and run verification only when challenged — by then, a node is
easy or an explorer suffices.

**What if the calendars all disappear one day?** Already-upgraded receipts
remain fully verifiable against the Bitcoin chain itself. (Pending ones would
be lost — another reason the hook stamps often.)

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
