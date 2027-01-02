---
name: kvb-code-review
metadata:
  cloud: true
description: >
  Before a push, review a change against repo standards, Quality checks,
  harness review skills, skeptics, memory; stamp it.
---

Cloud (`CLAUDE_CODE_REMOTE=true`): only `${CLAUDE_SKILL_DIR}/cloud.md`.

Read-only: never edits, stages, commits or pushes. Script:
`scripts/review.py` beside this file; every step passes `--repo <root>`,
from step 2 on `--target <spec>`.

## Step 1: target

Run `review.py target --repo <root>`, then ask one `AskUserQuestion` with
the four targets, the detected one first, `(Recommended)`:

1. **Staged changes** (`staged`).
2. **Pull request** (`pr <n>`; HEAD must be its head).
3. **Branch against the default branch** (`branch <main|master>`).
4. **Commit range** (`range <a>..<b>`; `range <upstream>..HEAD` is what a
   push sends; `range root..HEAD` the whole history of a first push).

No option: `merge <sha>` reviews only the remerge diff of the merge at HEAD,
refused unless both parents are pushed or stamped clean.

## Step 2: plan from memory

`review.py plan --target <spec> --harness <name> ... --occasion <o>
--runtime <harness>` with one `--harness` per read-only
review skill the harness lists (Claude Code: `code-review`,
`security-review`). `tiers.md` explains tier, effort and
models. It counts files; `--names` lists them. Later steps pass the same flags. A lens or finding
the memory holds at the same or a higher model and effort is never rerun or
rejudged; every clone on the host shares one memory.

## Step 3: lenses in parallel

In one message:

- **Scripts**: `review.py run --target <spec> --task <register task>
  [--measure "<command>"]` in the background; read `run.md` first
  (its one queue hold, memory cap, left-out files, 50-file limit, catalogs, design).
  The `catalogs` lens checks generated gettext catalogs, never their
  msgstr text. A push leaves `quality`, and in the skills repository
  `security`, to GitHub where it runs them; `secrets` runs here always.
- **Judging lenses** (`reviewer` in SMALL, else `standards` and `legal`)
  with missing files: one subagent each, its brief exactly what
  `review.py brief --lens <name>` prints, on the model and effort it names;
  its JSON answer goes to a scratch file and into
  `review.py record --lens <name> --findings <file>`, which refuses when
  the change moved since that brief: print it again.
- **Harness skills**: each listed one, read-only on the same target (never
  `--fix` or `--comment`), its findings as the same JSON array recorded
  with `--lens harness:<name> --harness <name>`.

## Step 4: skeptics

`review.py plan` lists every finding with the roles and models it still
needs. In one message: one skeptic subagent per lens for all its findings
(role `lens`) and one more per critical or high finding (role `blocker`);
each gets only
the finding, its hunk and the cited section, defaults to `refuted` on a
concrete hole, and answers `[{"key", "role", "verdict":
"confirmed|refuted", "evidence"}]` for `review.py judge --verdicts <file>`.

## Step 5: verdict

Show `review.py verdict --target <spec> --harness ...` verbatim: the table,
each lens's status, the standards read, `verdict: clean|blocked|pending`.
Clean means no confirmed critical or high finding. Below it the
`kvb-check-score/scripts/block.py` commit block, break risk and confidence
by the `kvb-check-break-risk` and `kvb-check-confidence` methods.

## Step 6: stamp

When the target is everything the push sends and the tracked tree is clean,
`review.py stamp --target <spec> --harness ...` records the verdict for
`HEAD^{tree}`; `review.py status` prints it. A new tree voids it; a
signing-only rewrite keeps it. The `kvb-org-organize` pre-bash hook
refuses every push row (`--check pushed:<dir>` or a push `--command`) for a
directory without a clean stamp, a waiver or the tier the push needs
(`tiers.md`).

## Step 7: waiver

Only when the operator wants this push despite the verdict: follow
`run.md` (waiver), from `review.py question` to `review.py waive --hub`.
Never type a waiver for the operator.
