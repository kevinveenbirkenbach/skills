---
name: kvb-release-cut
description: >
  Cut a release: audit the range since the last tag, changelog, one signed
  operator row.
---

This skill only orchestrates: the audit is Quality's `kvb-quality-audit`,
the message `kvb-release-changelog`, the signature the operator's passkey.
`${CLAUDE_SKILL_DIR}/scripts/cut.py` does every check that needs no
judgement and prints one JSON document; read its `state`, never an exit
code of `audit.py`, whose 0 means a written plan as well as a pass.

Every call below passes the same `--repo <root> --budget <n> --profile
quick|standard|deep` and, only for a range other than the newest `vX.Y.Z`
tag to HEAD, `--range <a>..HEAD`, or `--first` for a repository's first
release, whose range starts at the empty tree (`<start>` below: `git
hash-object -t tree /dev/null`); the audit steps add `--out <out>
--medusa <report> --quality <quality>`:

- `<quality>`: `~/.agents/skills`, holding `kvb-quality-audit` and
  `kvb-quality-security` from Quality's `make install` at the commit
  `pin.json` names;
- `<out>`: `councilroot.py dir release-cut <repository name>` of
  `kvb-org-organize`, outside the tracked tree, so attestations survive a
  reboot and an unchanged tree reuses its own;
- `<report>`: `<out>.medusa-<tree>.json`, beside `<out>`, never in it.

## 1. Request and pin

1. `cut.py request` derives the release on its own: tree, range, profile,
   budget and the pinned upstream. A checkout with changes or a range that
   changes no file stops here.
2. `cut.py pinned --quality <quality>` checks the install, the `quality`
   package files, the interpreter and `node` that `pin.json` names by
   absolute path and sha256; a refusal names the differing file. The audit
   runs from a private copy of the hashed files. Updating Quality or the pin
   is an operator row, never a local edit.

## 2. Seeds, then the audit

1. MEDUSA seeds: `security.py --repo <root> --base <start> --json` of
   `kvb-check-security` (its per-file cache skips reviewed blobs), its
   output in `<report>`.
2. `cut.py prepare`. `green` (a reused attestation or a documentation-only
   skip, which it says) goes to step 3 without an audit run; `plan` runs
   the audit; anything else stops with its `reason`.
3. On `plan`: step 3 of Quality's `kvb-quality-audit` on the plan, models
   per `kvb-org-route`, Docker and test phases through `queue.py hold`;
   then `cut.py attest --invocations <n> --tokens <n> --minutes <n>`.
   `blocked`: fix, commit, back to step 2.1. `partial` (deferred ledger
   units): finish them and attest again; a partial audit never passes.

A rejected MEDUSA seed is listed in `accepted`, never recorded: Quality's
attest writes its `security.py accept` command with the verdict's reason to
`<out>/accept-<tree>.txt`, and the operator accepts it by row.

## 3. Message and row

1. Run `kvb-release-changelog` and write its message, exactly the fenced
   block, to a scratch file outside the checkout; keep its bump.
2. `cut.py row --bump <bump> --message <file> --pkgmgr pkgmgr` prepares
   again, which reuses the attestation, checks that `pkgmgr` carries the
   `fix/release-cwd` change at the `pin.json` minimum and prints `row`: one
   `operator.py add` line with `--dir <root>` whose command checks the
   installed `cut.py` (`~/.agents/skills`, never a worktree) against the
   sha256 it shows, runs its `verify` of the attested tree, which fetches
   the upstream, so a commit, a change or an upstream commit after the
   audit stops it, then `pkgmgr release <bump> --no-publish -m $'...'`
   with the message inline, each program by absolute path. Install the
   skills first, then run that line. The row never uploads a package: the
   repository's CI publishes from the tag, and a repository without such a
   job publishes in its own operator row.

## 4. Hand over

Print the row's slug, the attested tree, the attestation's `tokens` and
`minutes` plus this session's (`kvb-check-efficiency`), and the accepted
seeds. Then offer `kvb-release` for the announcement.

Never run `pkgmgr release`, tag, push or edit the attestation: the operator
releases. Read `limits.md` next to this file when `cut.py` refuses a
repository or the operator asks what the row does not guard.
