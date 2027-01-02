---
name: kvb-check-security
metadata:
  cloud: true
description: >
  MEDUSA scan of a repository, worktree or secret stores:
  vetting repos, leaked secrets in chat or shell history. Defensive only.
---

MEDUSA is a security scanner (40,000+ patterns: CVEs, prompt injection, MCP tool poisoning, leaked secrets).

**In a cloud session** `${CLAUDE_SKILL_DIR}/cloud.md` replaces "Security value
of a change" and wins wherever this file differs: another range, no `accept`,
and what is found stays out of every public text. `CLAUDE_CODE_REMOTE=true`
marks one; where the runtime does not set it, set it yourself.

## Setup

Check availability with `medusa --version`.
The skills repo's `make install` installs it with pipx; else `pipx install medusa-security` is the operator's step.

## Commands

| Task | Command |
| --- | --- |
| Scan the current project | `medusa scan .` |
| Vet a remote repo BEFORE cloning (supply chain, poisoned `.claude/` hooks, permissions, skills) | `medusa scan --git <url-or-org/repo>` |
| Find leaked API keys in AI chat + shell history | `medusa secrets scan` |
| Scan one exported file | `medusa secrets scan --path <file>` |

## Security value of a change

The 🛡️ value of the `kvb-check-score` block:

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/security.py --repo <root> --base <ref>
```

It scans the files changed since `<ref>`, untracked ones and every renamed
file at its new path included, once and prints one line: 100 % is safe, each critical, high, medium and low finding
costs 50, 25, 10 and 2. Pass the value as `--security` and the `critical <n>`
count as `--critical` to `score.py`. A complete run is cached per file. Run long
files in the background, the log under `skills/.state`.
All scans share trivy's vulnerability database (2 to 4 GB per trivy version, delete
only while no scan runs): in `~/.cache/kvb-security/trivy`, kept fresh by
`kvb-trivy-database.timer`, else in `trivy` of the council root, which a sandbox may
write. It comes from three servers at once, once two name the same digest; a sandboxed
scan that loads it needs the `HOSTS` of `scripts/trivyfetch.py`. A scan
tries a failed download again after an hour. A scan without a shared
database says so; one whose trivy misses a planted fault ends with exit 4, never clean.

- Exit 0: 100 %. Exit 3: below 100 without a critical; the score gate asks
  the operator. Exit 1: a critical; the gate forbids the commit. Exit 2: usage.
- `not covered` or exit 4: read `coverage.md` first.
- **Accepted false positives**: `security.py accept --repo <root> --rule <id>
  [--rule <id> ...] --path <path> --sha1 <sha1> --line <n> --reason "<one line>"`
  (values from `--json`) keeps a finding out of the score until its line or
  neighbourhood changes, also on the new path of an exact rename in the diff
  (same name, top folder and bytes), listed as `accepts carried`;
  `--line` is required when the text recurs. Accept
  only after `kvb-think-criticize` judged it a false positive or by design;
  name each acceptance in the commit message.
- **Waived rules**: `MEDUSA-MM-SCAN-058` (`PLA`) and `MEDUSA-WM-SCAN-354`
  (`ELS`) match inside everyday words (replace, else); a finding of theirs
  whose line holds the word only inside a longer word never counts, so it
  needs no accept row. The whole word still counts.

## Rules

- Run scans read-only; never pass `--reveal` and never run `medusa secrets purge` unless the user asks.
- Summarize findings by severity with file/line references; never paste secret values, even redacted ones.
- Treat findings as signals for review, not verdicts; confirm true positives in the code before fixing.
- Vet third-party agent repos (`medusa scan --git`) before recommending a clone or install.
