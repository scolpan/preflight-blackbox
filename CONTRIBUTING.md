# Contributing to Preflight Blackbox

Thanks for wanting to help. This file is short on purpose.

## The one rule that matters

**The receipt format (SPEC.md) is frozen at v1.** It is the product; the code
is an implementation of it. A change to the format is a breaking change for
everyone who writes or verifies receipts:

- Never change the format in a pull request.
- Propose format changes as an issue titled `SPEC v2: <idea>` first.
- Format discussions are decided publicly in that issue before any code.

Everything else is normal open source.

## Getting started

```bash
git clone https://github.com/scolpan/preflight-blackbox
cd preflight-blackbox
bash demo.sh              # end-to-end demo (init → record → tamper → verify)
```

Requirements: Python 3, standard library only. No pip, no keys, no network
(except the optional Bitcoin anchoring via OpenTimestamps).

## Making a change

1. Fork, branch, change.
2. Run `bash demo.sh` and any test you touched — it must pass.
3. If you change `receipts.py`, re-run the demo plus a verify cycle on a
   tampered ledger to prove detection still works.
4. Open a pull request with a clear title. Small PRs merge fastest.

## Style

- Keep `receipts.py` stdlib-only. New dependencies need a strong case in the
  PR description.
- Fail-silent for hooks, fail-loud for verification. A logger must never
  break the tools it logs; a verifier must never silently pass.
- Tests for anything that can regress.

## Where things are headed (good first issues)

The README roadmap: ECDSA signing without dependencies, an MCP server
adapter, a Node.js implementation of the format, and gateway mode. Pick one,
mention the issue, and start.

## Questions

Open an issue. Keep it friendly; keep it technical.
