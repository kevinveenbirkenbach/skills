# Cloud session

`CLAUDE_CODE_REMOTE=true`: the scratchpad disappears with the session, so
what is worth keeping is carried now. There are no peers, no owner's home and
no list of shipped skills to compare a home with: one prepared folder,
`<none>`, stands for all three, and the consent and the round of questions
fall away.

```bash
mkdir -p <none>/skills && echo '{}' > <none>/skills-lock.json
transcend.py scan --state <scratchpad>/transcend.json --session-dir <scratchpad> --peers-root <none> --home <none> --skills-repo <none>
transcend.py mark --state <same> <path> carried|dropped|later
```

`<scratchpad>` is the folder you wrote your own helper scripts to; `<none>`
lies outside it. Compare the list with `ls`: a mistyped folder gives an empty
list and no error, and files named like a secret are left out; name those in
the report.

1. **Classify** every row. In the skills repository a script or skill goes
   by steps 3 to 5 of a round in `kvb-skill-transcend/cloud.md` (beside this
   folder, else below `skills/` of the repository). A test, and in any other
   repository every row, goes into this repository's test tree or scripts
   folder as its AGENTS.md says, one commit each on your branch, pushed;
   without a fitting place it is dropped, as is a one-off. Steps 3 to 5 there
   hold for every file; a carried test is red without the code it guards and
   brings no new framework.
2. **Rounds** as there, counted once for both skills. A repository without
   `skills/kvb-check-efficiency/scripts/tokens.py` gets one round.
3. **Leave behind** what the section of that name in `kvb-skill-tune/cloud.md`
   says, and the table of step 5 with the reason of each `later` row.
