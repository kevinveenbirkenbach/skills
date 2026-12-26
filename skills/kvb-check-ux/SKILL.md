---
name: kvb-check-ux
description: >
  UX of a change: rules, then heuristics.
---

The ✨ UX value of the score block, for pages and for every help text, error or
prompt a person reads. The rules and the heuristics live in Quality
(infinito-nexus/quality, 1.8.0 or newer); this skill only calls them.
Read-only: report, change nothing.

1. **Measured**, without a model:

   ```bash
   python3 ${CLAUDE_SKILL_DIR}/scripts/ux.py --repo <root> (--staged | --base <ref>)
   ```

   It prints the findings of Quality's `ux.*` rules and the value. `✨ ux –`
   means the change shows a person nothing: stop here, leave `--ux` out.
   Exit 2 means no value, never a pass; say what is missing.
2. **Judged**: read `~/.claude/skills/kvb-quality-review/ux.md` and judge the
   changed files by it: Nielsen's ten heuristics and the owner's design rules.
   Write the findings as it says into a file outside the repository, `[]` for
   none.
3. **Counted**: the same call with `--judgement <file>`. Quality refuses a
   finding whose rule, file or line does not exist and subtracts the others by
   severity; correct the finding, never the value. `~` marks a value that
   holds judged findings.
4. **Output**: the printed lines verbatim, then what you could not see. Neither
   step opens a page: contrast, layout and keyboard order in a browser stay
   unchecked unless you looked at a rendered page.

Pass the value to Quality's `score.py` as `--ux <n|~n>`; below 100 the gate
asks. `block.py` of `kvb-check-score` measures step 1 alone, so for a judged
value run `score.py` again with the `~<n>` of step 3.
