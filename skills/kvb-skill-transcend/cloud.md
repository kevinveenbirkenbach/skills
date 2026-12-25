# Cloud session

`CLAUDE_CODE_REMOTE=true`: the scratchpad disappears with the session, there
are no peers and no owner's home, and nobody confirms. This file replaces
the peers, homes and register of step 1, step 3, and in step 4 the mirrors,
the queue and "uncommitted": tests run directly, results are committed.

## Rounds

At most three. A round:

1. Note the base, `git rev-parse HEAD`, on a clean tree of your own branch.
2. Inventory: the scan of `kvb-transcend/cloud.md`, plus the moves you made
   three times or more in this session.
3. Classify by step 2. What you did not write yourself is dropped. Unsure
   means `later`, with the reason in the report.
4. Carry each kept script into this repository only: read it whole, make
   every path, name and value a parameter, add a test that is red without the
   script, and replace the prose or the commands it stands for with its call.
   Nobody reads it before the push: `python3
   skills/kvb-check-leaks/scripts/leaks.py scan <files>`, where the
   repository has it, exits 0 (it knows tokens and keys only), and you search
   the files for passwords, logins and hosts yourself. A script that holds a
   secret is dropped; the report names the file, never the value.
5. `transcend.py mark` every row: `carried`, `dropped` or `later`.
6. Measure the round: `python3
   skills/kvb-check-efficiency/scripts/tokens.py --repo . --base <base>
   --transcripts "$(mktemp -d)"`. 95 % or less: next round. More, or the
   third round done: stop.

How to measure, prove, commit and push one change: **Change** in
`kvb-skill-tune/cloud.md`. Each named file lies beside this folder, else below
`skills/` of the repository. A script that adds a call without replacing prose
costs a few tokens; it stays when it ends a move you really repeated.

## Leave behind

What **Leave behind** in `kvb-skill-tune/cloud.md` says; a memory entry of
step 2 is such a shared fact.
