---
name: kvb-check-score
metadata:
  cloud: true
description: >
  Score fix, break, tokens, velocity and security; run wherever confidence is reported.
---

Paste its two lines verbatim:

```bash
python3 ${CLAUDE_SKILL_DIR}/scripts/score.py --fix <0-100> --break <0-100> --efficiency <n|-|new> --speed <n|-> --security <n|~n> --critical <count>
```

Read `${CLAUDE_SKILL_DIR}/reference.md` for values, formula, labels and
full gate lines; `tables.md` before `--table`, `--commit-table`,
`--message-block` or `--value`; `journal.md` before journal reads or
refills; `${CLAUDE_SKILL_DIR}/../kvb-check-confidence/chain.md` for sources.

The second line is the gate verdict, first match wins:

- Exit 4, critical security finding: never commit, even approved; fix,
  rescan, rescore.
- Exit 1, fix under 90 or break over 5: 90/5 fails; commit only on the
  operator's word.
- Exit 3: ask what the cost buys or why each finding is acceptable; commit
  only on a yes.
- Exit 0: commit; 90/5 still needs `kvb-check-gate`'s `gate: green`.
- Exit 2: usage error; fix the cause, rescore.
