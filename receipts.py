#!/usr/bin/env python3
"""Preflight Receipts — reference implementation (Agent Action Receipt Format v1).

Python 3 standard library only. Optional ECDSA P-256 signing is enabled when
`--key FILE` is supplied and the `cryptography` package happens to be importable.
See SPEC.md for the format and README.md for usage.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

VERSION = 1
ZERO_HASH = "00" * 32
# secp256r1 group order (used for stdlib-only private-key validation)
P256_ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551

# Fixed canonical key order. `anchor` is never part of canonical bytes.
FIELD_ORDER = (
    "v",
    "agent_id",
    "seq",
    "prev",
    "ts",
    "action",
    "target",
    "input_hash",
    "result_hash",
    "key",
    "sig",
)
# Signed bytes exclude `sig` (and `anchor`, which is not in FIELD_ORDER).
BODY_FIELDS = FIELD_ORDER[:-1]

CRYPTO_NOTE = "signing requires `pip install cryptography` — running unsigned"
_HEX_CHARS = frozenset("0123456789abcdefABCDEF")


class ReceiptError(Exception):
    """A user-facing error (bad arguments, missing files, corrupt state)."""


# ---------------------------------------------------------------------------
# Canonicalization
# ---------------------------------------------------------------------------


def _canonical_json(obj: dict) -> bytes:
    return json.dumps(
        obj,
        separators=(",", ":"),
        ensure_ascii=False,
        sort_keys=False,
    ).encode("utf-8")


def canonical_body_bytes(receipt: dict) -> bytes:
    """Bytes signed by the operator key: fixed-order receipt without sig/anchor."""
    body = {k: receipt[k] for k in BODY_FIELDS if k in receipt}
    return _canonical_json(body)


def canonical_full_bytes(receipt: dict) -> bytes:
    """Bytes hashed for chaining: entire signed receipt, excluding anchor."""
    full = {k: receipt[k] for k in FIELD_ORDER if k in receipt}
    return _canonical_json(full)


def receipt_hash(receipt: dict) -> str:
    """sha256 hex of the full receipt (including sig if present, excluding anchor)."""
    return hashlib.sha256(canonical_full_bytes(receipt)).hexdigest()


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------


def ledger_path_for(agent_id: str) -> str:
    return f"{agent_id}.ledger.jsonl"


def head_path_for(agent_id: str) -> str:
    return f"{agent_id}.head.json"


def _write_head(path: str, head: dict) -> None:
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(head, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, path)
    except OSError as exc:
        raise ReceiptError(f"cannot write head file {path}: {exc}") from exc


def _read_head(path: str) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            head = json.load(fh)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return {}
    return head if isinstance(head, dict) else {}


def _iter_ledger_lines(path: str):
    """Yield (physical_line_number, line) for each non-blank ledger line."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            raw = fh.read()
    except FileNotFoundError as exc:
        raise ReceiptError(f"ledger {path} does not exist; run: receipts.py init <agent_id>") from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise ReceiptError(f"cannot read ledger {path}: {exc}") from exc
    for line_no, line in enumerate(raw.splitlines(), 1):
        if line.strip():
            yield line_no, line


# ---------------------------------------------------------------------------
# Optional crypto (imported lazily; stdlib-only when unavailable)
# ---------------------------------------------------------------------------


def _import_crypto():
    """Try to import `cryptography` at call time. Return (ec, hashes, serialization) or None."""
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
    except Exception:
        return None
    return ec, hashes, serialization


def _read_private_scalar(key_file: str) -> int:
    try:
        with open(key_file, "r", encoding="utf-8") as fh:
            text = fh.read()
    except OSError as exc:
        raise ReceiptError(f"cannot read key file {key_file!r}: {exc}") from exc
    token = "".join(text.split())
    if token[:2].lower() == "0x":
        token = token[2:]
    if len(token) != 64:
        raise ReceiptError(
            f"key file {key_file!r} must contain a 32-byte hex private key (64 hex chars)"
        )
    if any(c not in _HEX_CHARS for c in token):
        raise ReceiptError(f"key file {key_file!r} is not valid hex")
    scalar = int.from_bytes(bytes.fromhex(token), "big")
    if not 1 <= scalar < P256_ORDER:
        raise ReceiptError(f"private key in {key_file!r} is out of range for P-256")
    return scalar


def _derive_keypair(scalar: int, crypto):
    ec, _hashes, serialization = crypto
    private_key = ec.derive_private_key(scalar, ec.SECP256R1())
    pub_hex = private_key.public_key().public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    ).hex()
    return private_key, pub_hex


def _prepare_signer(key_file: str):
    """Return (private_key, public_hex, crypto) or None when cryptography is unavailable."""
    crypto = _import_crypto()
    if crypto is None:
        return None
    private_key, pub_hex = _derive_keypair(_read_private_scalar(key_file), crypto)
    return private_key, pub_hex, crypto


def _parse_public_key_hex(hex_text: str, crypto):
    ec = crypto[0]
    token = "".join(hex_text.split())
    if token[:2].lower() == "0x":
        token = token[2:]
    if len(token) % 2 or not token or any(c not in _HEX_CHARS for c in token):
        raise ReceiptError("public key is not valid hex")
    raw = bytes.fromhex(token)
    if len(raw) == 64:  # raw X||Y without the 0x04 prefix
        raw = b"\x04" + raw
    try:
        return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw)
    except Exception as exc:
        raise ReceiptError(f"public key is not a valid P-256 point: {exc}") from exc


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _out(text: str = "") -> None:
    data = (text + "\n").encode("utf-8")
    buf = getattr(sys.stdout, "buffer", None)
    if buf is not None:
        buf.write(data)
        buf.flush()
    else:
        sys.stdout.write(text + "\n")
        sys.stdout.flush()


def _err(text: str = "") -> None:
    data = (text + "\n").encode("utf-8")
    buf = getattr(sys.stderr, "buffer", None)
    if buf is not None:
        buf.write(data)
        buf.flush()
    else:
        sys.stderr.write(text + "\n")
        sys.stderr.flush()


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_hex(value) -> bool:
    return (
        isinstance(value, str)
        and len(value) > 0
        and len(value) % 2 == 0
        and all(c in _HEX_CHARS for c in value)
    )


def _is_hex64(value) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(c in _HEX_CHARS for c in value)


def _payload_hash(value: str) -> str:
    """sha256 hex of a literal UTF-8 string, or of file bytes when value names a file."""
    if os.path.isfile(value):
        try:
            with open(value, "rb") as fh:
                data = fh.read()
        except OSError as exc:
            raise ReceiptError(f"cannot read payload file {value!r}: {exc}") from exc
    else:
        data = value.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


def cmd_init(args) -> int:
    agent_id = args.agent_id
    ledger = ledger_path_for(agent_id)
    head_path = head_path_for(agent_id)

    if os.path.exists(ledger) and os.path.getsize(ledger) > 0:
        raise ReceiptError(
            f"refusing to overwrite non-empty ledger {ledger}; "
            "choose another agent_id or remove the existing ledger first"
        )

    key_file = None
    key_pub = None
    crypto_missing = False
    if args.key:
        key_file = os.path.abspath(args.key)
        scalar = _read_private_scalar(key_file)  # validate even in stdlib-only mode
        crypto = _import_crypto()
        if crypto is None:
            crypto_missing = True
        else:
            _private_key, key_pub = _derive_keypair(scalar, crypto)

    try:
        with open(ledger, "w", encoding="utf-8"):
            pass
    except OSError as exc:
        raise ReceiptError(f"cannot create ledger {ledger}: {exc}") from exc

    head = {
        "v": VERSION,
        "agent_id": agent_id,
        "ledger": ledger,
        "seq": 0,
        "prev": ZERO_HASH,
        "hash": ZERO_HASH,
    }
    if key_file is not None:
        head["key_file"] = key_file
    if key_pub is not None:
        head["key"] = key_pub
    _write_head(head_path, head)

    _out(f"Initialized {agent_id!r}: chain head seq=0 prev={ZERO_HASH}")
    _out(f"ledger: {ledger}")
    _out(f"head:   {head_path}")
    if key_file is None:
        _out("signing: disabled (unsigned mode; pass --key FILE to enable)")
    elif crypto_missing:
        _out(CRYPTO_NOTE)
    else:
        _out(f"signing: enabled (ECDSA P-256) public_key: {key_pub}")
    return 0


def cmd_record(args) -> int:
    agent_id = args.agent_id
    ledger = ledger_path_for(agent_id)

    entries = list(_iter_ledger_lines(ledger))
    if entries:
        last_line_no, last_line = entries[-1]
        try:
            last = json.loads(last_line)
        except ValueError as exc:
            raise ReceiptError(f"ledger {ledger} is corrupt at line {last_line_no}: {exc}") from exc
        if not isinstance(last, dict) or not _is_int(last.get("seq")) or last["seq"] < 0:
            raise ReceiptError(f"ledger {ledger} has an invalid last receipt at line {last_line_no}")
        seq = last["seq"] + 1
        prev = receipt_hash(last)
    else:
        seq = 0
        prev = ZERO_HASH

    receipt = {
        "v": VERSION,
        "agent_id": agent_id,
        "seq": seq,
        "prev": prev,
        "ts": int(time.time()),
        "action": args.action,
        "target": args.target,
        "input_hash": (
            _payload_hash(args.input)
            if args.input is not None
            else hashlib.sha256(b"").hexdigest()
        ),
    }
    if args.result is not None:
        receipt["result_hash"] = _payload_hash(args.result)

    # Sign if init stored a key file and cryptography is importable right now.
    head_path = head_path_for(agent_id)
    old_head = _read_head(head_path)
    key_file = old_head.get("key_file") if isinstance(old_head.get("key_file"), str) else None
    pub_hex = None
    if key_file:
        signer = _prepare_signer(key_file)
        if signer is None:
            _err(CRYPTO_NOTE)
        else:
            private_key, pub_hex, crypto = signer
            ec, hashes, _serialization = crypto
            receipt["key"] = pub_hex
            signature = private_key.sign(
                canonical_body_bytes(receipt), ec.ECDSA(hashes.SHA256())
            )
            receipt["sig"] = signature.hex()

    line = canonical_full_bytes(receipt).decode("utf-8")
    try:
        with open(ledger, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(line + "\n")
            fh.flush()
            os.fsync(fh.fileno())
    except OSError as exc:
        raise ReceiptError(f"cannot append to ledger {ledger}: {exc}") from exc

    new_head = {
        "v": VERSION,
        "agent_id": agent_id,
        "ledger": ledger,
        "seq": seq,
        "prev": prev,
        "hash": receipt_hash(receipt),
    }
    if key_file:
        new_head["key_file"] = key_file
    if pub_hex:
        new_head["key"] = pub_hex
    elif isinstance(old_head.get("key"), str):
        new_head["key"] = old_head["key"]
    _write_head(head_path, new_head)

    _out(line)
    return 0


def _validate_shape(receipt: dict, agent_id: str, expected_seq: int, expected_prev: str) -> list:
    reasons = []
    required = ("v", "agent_id", "seq", "prev", "ts", "action", "target", "input_hash")
    for field in required:
        if field not in receipt:
            reasons.append(f"missing field '{field}'")

    if "v" in receipt and (not _is_int(receipt["v"]) or receipt["v"] != VERSION):
        reasons.append(f"unsupported v {receipt['v']!r}")
    if "agent_id" in receipt and receipt["agent_id"] != agent_id:
        reasons.append(f"agent_id mismatch ({receipt['agent_id']!r})")
    if "seq" in receipt:
        if not _is_int(receipt["seq"]) or receipt["seq"] < 0:
            reasons.append("seq is not a non-negative integer")
        elif receipt["seq"] != expected_seq:
            reasons.append(f"seq mismatch (expected {expected_seq}, got {receipt['seq']})")
    if "prev" in receipt:
        if not _is_hex64(receipt["prev"]):
            reasons.append("prev is not 64 hex chars")
        elif receipt["prev"] != expected_prev:
            reasons.append(f"prev mismatch (expected {expected_prev}, got {receipt['prev']})")
    if "ts" in receipt and not _is_int(receipt["ts"]):
        reasons.append("ts is not an integer")
    for field in ("action", "target"):
        if field in receipt and not isinstance(receipt[field], str):
            reasons.append(f"{field} is not a string")
    if "input_hash" in receipt and not _is_hex64(receipt["input_hash"]):
        reasons.append("input_hash is not 64 hex chars")
    if "result_hash" in receipt and not _is_hex64(receipt["result_hash"]):
        reasons.append("result_hash is not 64 hex chars")

    has_sig = "sig" in receipt
    has_key = "key" in receipt
    if has_sig and not (_is_hex(receipt["sig"])):
        reasons.append("sig is not valid hex")
    if has_sig and not has_key:
        reasons.append("sig present without key")
    if has_key and not _is_hex(receipt["key"]):
        reasons.append("key is not valid hex")
    return reasons


def _verify_signature(
    receipt: dict,
    key_pub_provided: bool,
    key_pub_obj,
    crypto,
) -> list:
    reasons = []
    has_sig = "sig" in receipt
    if key_pub_provided and not has_sig:
        reasons.append("missing signature (--key-pub given)")
        return reasons
    if not key_pub_provided:
        return reasons  # signatures are only checked against an out-of-band key

    if "key" in receipt and crypto is not None and key_pub_obj is not None and _is_hex(receipt["key"]):
        try:
            receipt_key = _parse_public_key_hex(receipt["key"], crypto)
        except ReceiptError as exc:
            reasons.append(f"invalid key: {exc}")
        else:
            if receipt_key.public_numbers() != key_pub_obj.public_numbers():
                reasons.append("receipt key does not match --key-pub")

    if has_sig:
        if crypto is None:
            reasons.append("cannot verify signature: requires `pip install cryptography`")
        elif _is_hex(receipt["sig"]) and key_pub_obj is not None:
            ec, hashes, _serialization = crypto
            try:
                key_pub_obj.verify(
                    bytes.fromhex(receipt["sig"]),
                    canonical_body_bytes(receipt),
                    ec.ECDSA(hashes.SHA256()),
                )
            except Exception:
                reasons.append("signature does not verify against --key-pub")
    return reasons


def cmd_verify(args) -> int:
    agent_id = args.agent_id
    ledger = ledger_path_for(agent_id)
    if not os.path.exists(ledger):
        raise ReceiptError(f"ledger {ledger} does not exist")

    crypto = _import_crypto()
    key_pub_provided = args.key_pub is not None
    key_pub_obj = None
    if key_pub_provided and crypto is not None:
        try:
            key_pub_obj = _parse_public_key_hex(args.key_pub, crypto)
        except ReceiptError as exc:
            raise ReceiptError(f"invalid --key-pub: {exc}") from exc

    try:
        with open(ledger, "rb") as fh:
            raw_bytes = fh.read()
        raw_text = raw_bytes.decode("utf-8")
    except OSError as exc:
        raise ReceiptError(f"cannot read ledger {ledger}: {exc}") from exc
    except UnicodeDecodeError as exc:
        _out(f"FAIL line=1: ledger is not valid UTF-8 ({exc})")
        return 1

    all_ok = True
    failed_at = None
    expected_seq = 0
    expected_prev = ZERO_HASH

    for line_no, line in enumerate(raw_text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            receipt = json.loads(line)
        except Exception as exc:
            all_ok = False
            if failed_at is None:
                failed_at = f"line {line_no}"
            _out(f"FAIL line={line_no}: invalid JSON: {exc}")
            continue
        if not isinstance(receipt, dict):
            all_ok = False
            if failed_at is None:
                failed_at = f"line {line_no}"
            _out(f"FAIL line={line_no}: receipt is not a JSON object")
            continue

        seq_label = receipt["seq"] if _is_int(receipt.get("seq")) else f"line={line_no}"
        if failed_at is not None:
            _out(f"FAIL seq={seq_label}: chain invalidated by earlier failure ({failed_at})")
            continue

        reasons = _validate_shape(receipt, agent_id, expected_seq, expected_prev)
        reasons.extend(_verify_signature(receipt, key_pub_provided, key_pub_obj, crypto))
        if reasons:
            all_ok = False
            failed_at = f"seq {seq_label}"
            _out(f"FAIL seq={seq_label}: " + "; ".join(reasons))
            continue

        digest = receipt_hash(receipt)
        _out(f"OK seq={receipt['seq']} hash={digest}")
        expected_seq += 1
        expected_prev = digest

    return 0 if all_ok else 1


def cmd_head(args) -> int:
    agent_id = args.agent_id
    ledger = ledger_path_for(agent_id)
    entries = list(_iter_ledger_lines(ledger))
    if not entries:
        # The empty chain's head is the 32-zero-byte anchor written by init.
        _out(ZERO_HASH)
        return 0
    line_no, last_line = entries[-1]
    try:
        last = json.loads(last_line)
    except ValueError as exc:
        raise ReceiptError(f"ledger {ledger} is corrupt at line {line_no}: {exc}") from exc
    if not isinstance(last, dict):
        raise ReceiptError(f"ledger {ledger} is corrupt at line {line_no}")
    _out(receipt_hash(last))
    return 0


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="receipts.py",
        description="Preflight Receipts — signed, chained records of agent actions (v1).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="create a chain head and empty ledger for an agent")
    p_init.add_argument("agent_id")
    p_init.add_argument("--key", metavar="FILE", help="file with a 32-byte hex P-256 private key")
    p_init.set_defaults(func=cmd_init)

    p_record = sub.add_parser("record", help="append the next signed receipt to the ledger")
    p_record.add_argument("agent_id")
    p_record.add_argument("--action", required=True, metavar="STR", help="short machine-readable verb")
    p_record.add_argument("--target", required=True, metavar="STR", help="what was acted upon")
    p_record.add_argument("--input", metavar="STR|FILE", help="payload string, or path to a file")
    p_record.add_argument("--result", metavar="STR|FILE", help="result string, or path to a file")
    p_record.set_defaults(func=cmd_record)

    p_verify = sub.add_parser("verify", help="verify a ledger chain")
    p_verify.add_argument("agent_id")
    p_verify.add_argument(
        "--key-pub", metavar="HEX", help="signer public key hex (uncompressed, compressed, or raw X||Y)"
    )
    p_verify.set_defaults(func=cmd_verify)

    p_head = sub.add_parser("head", help="print the last receipt's hash (the anchor value)")
    p_head.add_argument("agent_id")
    p_anchor = sub.add_parser("anchor", help="anchor the current head hash (ots/file/chain)")
    p_anchor.add_argument("agent_id")
    p_anchor.add_argument("--to", choices=["ots", "file", "chain"], default="ots")
    p_anchor.set_defaults(func=cmd_anchor)
    p_show = sub.add_parser("show", help="human-readable ledger view")
    p_show.add_argument("agent_id")
    p_show.add_argument("--described", action="store_true", help="include sidecar descriptions")
    p_show.set_defaults(func=cmd_show)
    p_head.set_defaults(func=cmd_head)

    return parser




def _head_hash(agent_id):
    ledger = ledger_path_for(agent_id)
    entries = list(_iter_ledger_lines(ledger))
    if not entries:
        return ZERO_HASH
    line_no, last_line = entries[-1]
    try:
        last = json.loads(last_line)
    except ValueError as exc:
        raise ReceiptError(f"ledger {ledger} is corrupt at line {line_no}: {exc}") from exc
    return receipt_hash(last)

def cmd_anchor(args):
    """Anchor the current head hash. Backends: ots (Bitcoin timestamps,
    free), file (local record), chain (print an OP_RETURN payload for any
    chain). GitHub is deliberately NOT a backend — a repo is not a witness."""
    agent_id = args.agent_id
    head = _head_hash(agent_id)
    out_dir = "anchors"
    os.makedirs(out_dir, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    f = os.path.join(out_dir, f"{agent_id}-{stamp}.txt")
    with open(f, "w") as fh:
        fh.write(head + "\n")
    rec = {"agent_id": agent_id, "head": head,
           "ts": int(time.time()), "backend": args.to, "file": f}
    with open(os.path.join(out_dir, "anchors.jsonl"), "a") as fh:
        fh.write(json.dumps(rec) + "\n")
    if args.to == "ots":
        ots = shutil.which("ots")
        if not ots and os.path.exists(os.path.expanduser("~/.venvs/ots/bin/ots")):
            ots = os.path.expanduser("~/.venvs/ots/bin/ots")
        if not ots:
            print(f"anchor saved: {f}")
            print("ots client not found — install opentimestamps-client to stamp to Bitcoin")
            return 1
        r = subprocess.run([ots, "stamp", f], capture_output=True, text=True)
        print(r.stdout.strip() or r.stderr.strip())
        if os.path.exists(f + ".ots"):
            print(f"Bitcoin timestamp submitted: {f}.ots")
            print("run `ots upgrade <file>.ots` after a few hours to attach the Bitcoin proof")
        else:
            print(f"anchor saved: {f} (stamp submission failed; retry later)")
    elif args.to == "chain":
        print(f"anchor saved: {f}")
        print(f"OP_RETURN payload (any chain, 32 bytes): {head}")
        print("send a transaction with that as the OP_RETURN data to timestamp it on-chain")
    else:
        print(f"anchor saved: {f}")
    return 0


def cmd_show(args):
    """Human-readable ledger view: seq, time, action, target."""
    import datetime as _dt
    ledger = ledger_path_for(args.agent_id)
    if not os.path.exists(ledger):
        print("error: ledger %s does not exist" % ledger, file=sys.stderr)
        return 1
    rows = []
    for line in open(ledger):
        line = line.strip()
        if not line:
            continue
        r = json.loads(line)
        t = _dt.datetime.fromtimestamp(r["ts"], _dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        rows.append((r["seq"], t, r["action"], r["target"]))
    if not rows:
        print("(empty ledger)")
        return 0
    desc = {}
    if args.described:
        side = os.path.join(os.path.dirname(ledger), args.agent_id + ".described.jsonl")
        if os.path.exists(side):
            for line in open(side):
                line = line.strip()
                if line:
                    d = json.loads(line)
                    if d.get("desc"):
                        desc[d["seq"]] = d["desc"]
    print("%-4s  %-19s  %-14s  %s" % ("seq", "time (UTC)", "action", "target"))
    print("-" * 96)
    for seq, t, a, tgt in rows:
        print("%-4s  %-19s  %-14s  %s" % (seq, t, a, tgt))
        if seq in desc:
            print("      %s" % desc[seq])
    print("-" * 96)
    print("records: %d" % len(rows))
    return 0

def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except ReceiptError as exc:
        _err(f"error: {exc}")
        return 2


if __name__ == "__main__":
    sys.exit(main())
