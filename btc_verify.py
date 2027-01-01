#!/usr/bin/env python3
# btc_verify.py — node-free verification of an OpenTimestamps receipt
# against the Bitcoin chain. For compliance users: one command, independent
# public explorers, no bitcoind, no RPC, no config.
#
# Usage: btc_verify.py <receipt.ots> [--wait]
# Requires the opentimestamps lib (the OTS venv, or pip install).
#
# How it verifies:
#   1. The receipt's op-chain is walked from the file digest up to the raw
#      calendar transaction embedded in the chain (parsing the receipt already
#      recomputes every result digest, so a broken op breaks the parse).
#   2. The transaction's txid is looked up on two independent public explorers;
#      both must confirm it in the same block at the same time.
#   3. The transaction's OP_RETURN payload must equal a digest on the receipt's
#      own chain — i.e. the transaction provably commits this receipt.
#   4. Therefore the file digest existed before that block's timestamp, and
#      no calendar-provided merkle path is trusted at all.
import datetime
import hashlib
import json
import os
import sys
import time
import urllib.request

from opentimestamps.core.notary import (BitcoinBlockHeaderAttestation,
                                        PendingAttestation, VerificationError)
from opentimestamps.core.serialize import StreamDeserializationContext
from opentimestamps.core.timestamp import DetachedTimestampFile
from types import SimpleNamespace
from otsclient.cmds import upgrade_timestamp

EXPLORERS = {
    "blockstream.info": "https://blockstream.info/api",
    "mempool.space": "https://mempool.space/api",
}

class BlockHeader:
    def __init__(self, merkle_root_hex, ntime):
        self.hashMerkleRoot = bytes.fromhex(merkle_root_hex)
        self.nTime = ntime

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "preflight-blackbox/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)

def get_text(url):
    req = urllib.request.Request(url, headers={"User-Agent": "preflight-blackbox/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode().strip()

def block_at_height(explorer, base, height):
    block_hash = get_text(f"{base}/block-height/{height}")   # plain hash, not JSON
    block = get(f"{base}/block/{block_hash}")
    return block_hash, block["merkle_root"], block["timestamp"]

def opreturn_payloads(tx_json):
    """Hex payloads of every OP_RETURN output (6a <len> <data>)."""
    out = []
    for vout in tx_json.get("vout", []):
        spk = vout.get("scriptpubkey", "")
        if spk.startswith("6a"):
            try:
                length = int(spk[2:4], 16)
                data = spk[4:4 + 2 * length]
                if data:
                    out.append(data)
            except (ValueError, IndexError):
                continue
    return out

def main():
    args = sys.argv[1:]
    wait = "--wait" in args
    if wait:
        args.remove("--wait")
    if len(args) != 1:
        print("usage: btc_verify.py <receipt.ots> [--wait]")
        return 2
    path = args[0]
    if wait:
        for attempt in range(1, 73):  # up to 6 hours, every 5 minutes
            rc = verify_once(path)
            if rc == 0:
                return 0
            print(f"attempt {attempt}: waiting 5 minutes for the calendar cycle...")
            time.sleep(300)
        return 1
    return verify_once(path)

def verify_once(path):
    with open(path, "rb") as fd:
        try:
            dts = DetachedTimestampFile.deserialize(StreamDeserializationContext(fd))
        except Exception as e:
            print(f"FAILED to parse receipt: {e}")
            return 1

    # file-integrity check: the anchored file must still hash to file_digest
    target = path[:-4] if path.endswith(".ots") else None
    if target and os.path.exists(target):
        with open(target, "rb") as tf:
            actual = dts.file_hash_op.hash_fd(tf)
        if actual != dts.file_digest:
            print("FAILED: the anchored file has been modified since stamping")
            print(f"  receipt expects {dts.file_digest.hex()}")
            print(f"  file now hashes {actual.hex()}")
            return 1
        print(f"file intact: {os.path.basename(target)} matches the receipt")
    else:
        print("note: anchored file not found next to the receipt — verifying digest only")

    # in-memory upgrade: ask the calendars the receipt names for their
    # commitment chains. Trusting them here is safe — nothing they answer is
    # taken as proof until a real transaction shows up in a real Bitcoin
    # block on two independent explorers.
    try:
        from otsclient.cache import TimestampCache
        from otsclient.cmds import is_timestamp_complete
        pending_uris = {att.uri for _, att in dts.timestamp.all_attestations()
                        if isinstance(att, PendingAttestation)}
        ua = SimpleNamespace(cache=TimestampCache(None), calendar_urls=[],
                             timeout=5, whitelist=pending_uris,
                             wait=False, wait_interval=5, m=2, dry_run=False,
                             use_bitcoin=True, use_btc_wallet=False, files=[],
                             setup_bitcoin=None)
        for _ in range(6):  # bounded rounds; the outer --wait loop owns the long waits
            changed = upgrade_timestamp(dts.timestamp, ua)
            if not changed or is_timestamp_complete(dts.timestamp, ua):
                break
            time.sleep(5)
    except Exception as e:
        print(f"note: in-memory upgrade failed ({e}) — trying what is on disk")

    # Collect every raw Bitcoin transaction embedded in the receipt chain,
    # with the digests on the path from the file digest down to each one.
    tx_nodes = []
    def walk(node, ancestors):
        m = node.msg
        if 60 <= len(m) <= 4000 and m[:4] in (bytes.fromhex("01000000"),
                                              bytes.fromhex("02000000")):
            tx_nodes.append((node, list(ancestors)))
        ancestors.append(node)
        for child in node.ops.values():
            walk(child, ancestors)
        ancestors.pop()
    walk(dts.timestamp, [])

    results = []  # (txid, height, block_time, committed_digest)
    for node, ancestors in tx_nodes:
        txid = hashlib.sha256(hashlib.sha256(node.msg).digest()).digest()[::-1].hex()
        infos = []
        for name, base in EXPLORERS.items():
            try:
                d = get(f"{base}/tx/{txid}")
                st = d["status"]
                if not st.get("confirmed"):
                    print(f"explorer {name}: tx {txid[:16]}… exists but is unconfirmed")
                    continue
                infos.append((name, st["block_height"], st["block_time"],
                              opreturn_payloads(d)))
            except Exception as e:
                print(f"explorer {name}: tx {txid[:16]}… not found or fetch failed ({e})")
        if len(infos) < 2:
            continue  # both explorers must confirm the same transaction
        if len({i[1] for i in infos}) != 1 or len({i[2] for i in infos}) != 1:
            print(f"tx {txid[:16]}…: explorers disagree about its block — skipping")
            continue

        name, height, btime, payloads = infos[0]
        ancestor_digests = {a.msg for a in ancestors}
        committed = None
        for payload in payloads:
            try:
                digest = bytes.fromhex(payload)
            except ValueError:
                continue
            if digest in ancestor_digests:
                committed = digest
                break
        if committed is None:
            continue  # this calendar tx does not commit this receipt's chain

        when = datetime.datetime.fromtimestamp(btime, datetime.timezone.utc)
        print(f"calendar tx {txid}: confirmed in Bitcoin block {height} at "
              f"{when.strftime('%Y-%m-%d %H:%M:%S')} UTC")
        print(f"  OP_RETURN commits {committed.hex()[:16]}… — a digest on this "
              f"receipt's chain ({name} and one other explorer agree)")
        results.append((txid, height, btime, committed))

    if results:
        earliest = min(r[2] for r in results)
        when = datetime.datetime.fromtimestamp(earliest, datetime.timezone.utc)
        print(f"existence attested before {when.strftime('%Y-%m-%d %H:%M:%S')} UTC "
              f"({len(results)} independent calendar commitment(s))")
        print("BITCOIN-VERIFIED")
        return 0

    # Fallback for receipts that already carry a complete calendar path to the
    # block merkle root (e.g. fully upgraded by the OTS CLI on disk).
    verified = 0
    pending = 0
    for msg, att in dts.timestamp.all_attestations():
        if isinstance(att, BitcoinBlockHeaderAttestation):
            roots = []
            for name, base in EXPLORERS.items():
                try:
                    block_hash, merkle_root, ntime = block_at_height(name, base, att.height)
                    roots.append((name, block_hash, merkle_root, ntime))
                except Exception as e:
                    print(f"explorer {name}: fetch failed ({e})")
            if not roots:
                print("FAILED: no explorer data reachable")
                return 1
            if len({r[2] for r in roots}) != 1:
                print("FAILED: explorers disagree about the block")
                for n, h, m, t in roots:
                    print(f"  {n}: block {att.height} hash {h[:20]}… root {m}")
                return 1
            _, _, merkle_root, ntime = roots[0]
            try:
                attested_time = att.verify_against_blockheader(msg, BlockHeader(merkle_root, ntime))
                when = datetime.datetime.fromtimestamp(attested_time, datetime.timezone.utc)
                print(f"Bitcoin block {att.height}: VERIFIED — the hash existed at {when} UTC")
                print(f"  merkle root {merkle_root} (agreed by {len(roots)} explorers)")
                verified += 1
            except VerificationError as e:
                print(f"Bitcoin block {att.height}: path incomplete — {e}")
        elif isinstance(att, PendingAttestation):
            pending += 1

    if pending:
        print(f"note: {pending} calendar attestation(s) still pending — one verified attestation is enough")
    if verified >= 1:
        print("BITCOIN-VERIFIED")
        return 0
    print("NOT-YET-VERIFIED (the calendar cycle is still completing — retry later or use --wait)")
    return 1

if __name__ == "__main__":
    sys.exit(main())
