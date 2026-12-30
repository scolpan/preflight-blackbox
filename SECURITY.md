# Security policy

Preflight Blackbox is security-adjacent software: it produces evidence people
will rely on. Take findings seriously.

## Reporting a vulnerability

**Do not open a public issue.** Email a description with a reproduction to the
maintainer's GitHub profile address, or open a private security advisory via
GitHub (Security → Advisories → New draft advisory).

Include: affected version, the scenario, and a reproduction if possible.

## What we care about most

- Anything that breaks hash-chain verification (a tampered ledger passing
  `verify`, or a valid ledger failing it)
- Anything that breaks canonicalization (two different records serializing
  identically, or one record serializing two ways)
- Anchor receipt handling that could misattribute or backdate

## Response

Acknowledgment within a week for plausible reports. Fixes ship as point
releases. Credit given in the release notes unless you ask otherwise.
