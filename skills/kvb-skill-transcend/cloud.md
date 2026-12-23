# Cloud session

`CLAUDE_CODE_REMOTE=true`: the scratchpad disappears with the session, there
are no peers and no owner's home, and nobody confirms. This file replaces
the peers, homes and register of step 1, step 3, and in step 4 the mirrors,
the queue and "uncommitted": tests run directly, results are committed.

## Rounds

At most three. A round:

1. Note the base, `git rev-parse HEAD`, on a clean tree of your own branch.
2. Inventory: `python3 skills/kvb-transcend/scripts/transcend.py scan --state
   <scratchpad>/transcend.json --session-dir <scratchpad>`, where the
   scratchpad is the folder you wrote helper scripts to, plus the moves you
   made three times or more in this session.
3. Classify by step 2. Unsure means `later`, with the reason in the report.
4. Carry each kept script into this repository only: read it whole, make
   every path, name and value a parameter, add a test that is red without the
   script, and replace the prose or the commands it stands for with its call
   (a `SKILL.md` holds at most 600 words). One commit each, proven by a fresh
   subagent that uses the new text, or by you when you cannot start one.
5. `transcend.py mark` every row: `carried`, `dropped` or `later`.
6. Measure the round: `python3
   skills/kvb-check-efficiency/scripts/tokens.py --repo . --base <base>
   --transcripts "$(mktemp -d)"`. 95 % or less: next round. More, or
   the third round done: stop.

How to measure, prove, commit and push one change: **Change** in
`kvb-skill-tune/cloud.md` (beside this folder, else below `skills/` of the
repository). A script that adds a call without replacing prose costs a few
tokens; it stays when it ends a move you really repeated.

## Leave behind

- `cloud-agent ask --way "<what you took>; undo: git revert <sha>"
  "<question>"` for each choice the owner may want otherwise; it returns at
  once.
- What step 2 would make a memory entry: one line under "Shared facts" in
  the text of the pull request; no pull request: in your last answer.
