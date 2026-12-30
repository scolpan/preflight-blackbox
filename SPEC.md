# Preflight Receipts — Agent Action Receipt Format v1

> **Facts, not verdicts.** A minimal, blockchain-agnostic format for recording what
> an AI agent did, in a way anyone can verify later. This is the black box, not
> the bouncer: we record what happened; we do not judge what should have happened.

## The problem

Agents act in the world — moving money, calling APIs, changing state. When
something goes wrong, the question everyone asks is "what did the agent do, and
can you prove it?" Today the answer is usually a vendor's own log — written by
the same party whose behavior is in question. A receipt that only the accused
can write proves nothing. This format exists so that the record is:

1. **Canonical** — one deterministic serialization, no ambiguity about what was signed.
2. **Chained** — each receipt commits to the previous one, so the record cannot be
   reordered or spliced without detection.
3. **Signed** (optional but expected) — the agent's operator key signs each receipt.
4. **Anchorable** — the chain head can be posted to any tamper-evident store:
   a file ledger, an HTTP verifier, or a blockchain (any chain that can hold 32 bytes).
   The format does not require a chain; it never prevents one.

## Receipt fields

```json
{
  "v": 1,
  "agent_id": "string — stable identifier for the agent (name, did, pubkey hash)",
  "seq": 0,
  "prev": "hex sha256 of the previous receipt, or 32 zero bytes for seq 0",
  "ts": 0,
  "action": "string — short machine-readable verb, e.g. \"tool_call\"",
  "target": "string — what was acted upon (URL, address, file path, tool name)",
  "input_hash": "hex sha256 of the canonical input payload",
  "result_hash": "hex sha256 of the canonical result payload (optional)",
  "key": "hex public key of the signer (optional when unsigned)",
  "sig": "hex signature over the canonical receipt body (optional)",
  "anchor": {"type": "none|file|http|chain", "ref": "string — location or txid"} 
}
```

## Canonicalization

The signed/hashed bytes are the UTF-8 JSON of the receipt with `sig` and `anchor`
REMOVED, keys in the fixed order above, no whitespace, numbers as decimal. If two
implementations disagree on the canonical bytes, they produce different hashes —
so the reference implementation is the authority, and this spec names it.

## Chaining

`prev` is the sha256 of the *entire signed receipt* (including `sig`, excluding
`anchor`). To verify a chain: recompute each hash, check each `prev` matches,
check `seq` increments, check signatures against the operator key. A break
anywhere invalidates everything after it — detection, not prevention.

## Anchoring

`anchor` is written last and is metadata about publication, not part of the
signed body. v1 reference anchors: `none` (private chain), `file` (local ledger),
`http` (POST the head to a verifier endpoint). Chain anchoring is a documented
adapter interface: anything that can immutably hold 32 bytes qualifies. The
receipts are chain-agnostic by design — the chain is a witness, not a party.

## Honesty section

- Related work exists and is more ambitious: IETF draft-sahu-agent-action-receipts-01
  and draft-marques-asqav-compliance-receipts-07 (compliance profiles for NYDFS
  500 / SEC 17a-4 / HIPAA / CIRCIA). This format is intentionally SMALLER: no
  compliance profiles, no negotiation, one canonical form, reference
  implementation included. Small things get adopted; standards get drafted.
- Adoption today is approximately zero across the category (measured, Dec 2026).
  This reference exists so that when the mandate arrives — or when the first
  counterparty demands proof — the format and the code are already public.
- Verification requires the signer's public key to be known out-of-band.
  Key distribution is deliberately out of scope.
