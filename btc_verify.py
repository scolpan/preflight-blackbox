#!/usr/bin/env python3
# btc_verify.py — node-free verification of an OpenTimestamps receipt
# against the Bitcoin chain. For compliance users: one command, independent
# public explorers, no bitcoind, no RPC, no config.
#
# Usage: btc_verify.py <receipt.ots>
# Requires the opentimestamps lib (the OTS venv, or pip install).
import json
import os
import sys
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
        import time as _t
        for attempt in range(1, 73):  # up to 6 hours, every 5 minutes
            rc = verify_once(path)
            if rc == 0:
                return 0
            print(f"attempt {attempt}: waiting 5 minutes for the calendar cycle...")
            _t.sleep(300)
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

    # in-memory upgrade: fetch the calendar's commitment ops (merkle paths)
    # so the Bitcoin attestation sits at the block's merkle root — mirrors
    # the OTS CLI's verify flow, node-free.
    try:
        ua = SimpleNamespace(cache={}, calendar_urls=[], timeout=5, whitelist=set())
        upgrade_timestamp(dts.timestamp, ua)
    except Exception as e:
        print(f"note: in-memory upgrade failed ({e}) — trying what is on disk")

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
                import datetime
                when = datetime.datetime.fromtimestamp(attested_time, datetime.timezone.utc)
                print(f"Bitcoin block {att.height}: VERIFIED — the hash existed at {when} UTC")
                print(f"  merkle root {merkle_root} (agreed by {len(roots)} explorers)")
                verified += 1
            except VerificationError as e:
                print(f"Bitcoin block {att.height}: FAILED — {e}")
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
