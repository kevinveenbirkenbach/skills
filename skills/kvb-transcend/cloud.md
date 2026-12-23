# Cloud session

`CLAUDE_CODE_REMOTE=true`: the scratchpad disappears with the session, so
what is worth keeping is carried now. There are no peers and no owner's home:
the scan gets one source, and the consent and the round of questions fall
away.

```bash
transcend.py scan --state <scratchpad>/transcend.json --session-dir <scratchpad>
transcend.py mark --state <same> <path> carried|dropped|later
```

`<scratchpad>` is the folder you wrote your own helper scripts to; exit 2
means it does not exist.

1. **Classify** every row: a script or skill for the skills repository goes
   by `kvb-skill-transcend`, a test and everything in any other repository by
   steps 2 and 4 of `kvb-code-transcend`, without its questions, queue and
   "uncommitted". Drop a one-off, anything with a secret and what fits a
   single host. The scan leaves out files named like a secret; name them in
   the report.
2. **Carry** without asking, only into this repository, one commit each on
   your branch, pushed: the whole script read, its paths and values made
   parameters, a test that is red without it. Never merge or push another
   branch.
3. **Mark** every row with its verdict.
4. **Rounds**: scan again after the last row, at most three rounds. The next
   round starts only when this one gained five percent or more: `python3
   skills/kvb-check-efficiency/scripts/tokens.py --repo . --base <commit
   before the round> --transcripts "$(mktemp -d)"` prints 95 % or less. A
   repository without that script gets one round.
5. **Leave behind** the table of step 5, `later` rows with their reason, and
   per choice the owner may want otherwise `cloud-agent ask --way "<what you
   took>; undo: git revert <sha>" "<question>"`, which returns at once.
