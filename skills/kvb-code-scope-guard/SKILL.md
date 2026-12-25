---
name: kvb-code-scope-guard
metadata:
  cloud: true
description: >
  Deliver exactly what was asked. Trigger on tasks creating files, commands
  or commits, hand-overs, or why something unrequested exists.
---

Before creating anything the request did not name, find the sentence
asking for it: no sentence, no artifact. Cloud (`CLAUDE_CODE_REMOTE=true`):
`${CLAUDE_SKILL_DIR}/cloud.md` first.

1. No permanent scaffolding for one-off needs.
2. Path-scope every `git add`: never `-A`, never `.`.
3. Report adjacent defects in one line, unfixed, unless blocking.
4. Hand over exactly what was asked.

Name what seems missing in one sentence, finish the scope; widening is
the operator's call. Contested: `${CLAUDE_SKILL_DIR}/reference.md`.
