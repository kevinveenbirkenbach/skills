# Perform: rating a subagent's result

Once you have judged the result, rate it under the same Agent `description`:

```bash
${CLAUDE_SKILL_DIR}/scripts/log.py feedback --description "<description>" --completed yes|no --tests pass|fail|none --redo yes|no
```

`--redo yes` when the default had to redo or finish the work. When the
operator later asks a follow-up about that result or corrects it:

```bash
${CLAUDE_SKILL_DIR}/scripts/log.py followup --description "<description>" --text "<question or correction>"
```

Then log the run the router scores (wall time, tokens, outcome; class, tier,
model, effort and mode come from the spawn line):

```bash
${CLAUDE_SKILL_DIR}/scripts/log.py run --description "<description>" --minutes <M> --tokens <N|unknown> --outcome ok|rework|failed|escalated
```

All sessions share `subagent-model.jsonl` in the folder `councilroot.py
durable` of `kvb-org-organize` prints; a sandbox that cannot write it gets the
line printed as `pending:`, and the PostToolUse hook stores it. In a cloud
session the log belongs to that session alone and ends with it, no hook
stores a `pending:` line, and `--minutes` is the duration your spawn tool
reports, turned into minutes: 3600 ms are 0.06.
