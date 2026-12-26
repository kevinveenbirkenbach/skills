---
name: kvb-code-clean
metadata:
  cloud: true
description: >
  Purge comments, forbid defaults, check SPOT, DRY, SRP, coupling. Run
  AUTOMATICALLY while coding and before every commit or stage request.
---

Cloud (`CLAUDE_CODE_REMOTE=true`): only `${CLAUDE_SKILL_DIR}/cloud.md`.

Run first, unasked; step 2 also binds while coding. Target: added lines of
`git diff` and `git diff --cached`. Never stage to run a check; re-stage
exactly what was staged. Steps 1 to 3 take `--staged` (index only) or
`--file <path>` (untracked).

1. Delete each added comment but an exception, parameter doc or nocheck
   directive (`${CLAUDE_SKILL_DIR}/comments.md`). Rerun
   `${CLAUDE_SKILL_DIR}/scripts/comments.py --repo <dir>` until only kept
   hits remain (exit 1: hits); run the repository's comment lint too.
2. Every parameter, setting and environment lookup comes from its caller;
   a missing one aborts naming the key and where to set it. Run
   `${CLAUDE_SKILL_DIR}/scripts/defaults.py --repo <dir>`; exit 1: hits,
   judged by `defaults.md`.
3. Run `${CLAUDE_SKILL_DIR}/../kvb-check-principles/scripts/principles.py
   --repo <dir> --ccn 10 --nloc 50 --params 5 --min-tokens 50` and the
   other `kvb-check-principles` lenses; fix in place or table per
   `reference.md`.
4. Run `${CLAUDE_SKILL_DIR}/scripts/quality_check.py --repo <dir> --staged`
   (`--base <ref>` for a range); it calls `$HOME/.nix-profile/bin/quality`
   by absolute path, never via `PATH`. Exit 1: findings.

Exit 2 in step 3 (tool missing from `PATH`) or 4 (quality missing or
failing): a failure to fix, never a pass. Tests prove logic: feed
inputs, run the code, assert the result. A test only finding text in a
file or restating a configured value is deleted or rewritten, never waived
(enforced by Quality's `test.text-presence` and `test.value-pinning`;
shapes: `../kvb-code-review/tests.md`).

Report every step as `reference.md` says; penalty:
`${CLAUDE_SKILL_DIR}/../kvb-check-confidence/chain.md`.
