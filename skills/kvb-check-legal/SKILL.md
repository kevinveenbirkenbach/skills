---
name: kvb-check-legal
metadata:
  cloud: true
description: >
  Check a commit's licences, attribution, copied snippets, GDPR,
  trademarks. Run AUTOMATICALLY before every requested commit;
  also on "rechtlich prüfen", "lizenz prüfen".
---

Find what makes the change unlawful to distribute, reading licence
texts under German and EU law; not legal advice.

**In a cloud session** (`CLAUDE_CODE_REMOTE=true`) follow
`${CLAUDE_SKILL_DIR}/cloud.md` in place of everything below: its script,
`${CLAUDE_SKILL_DIR}/scripts/legal_scope.py`, names what to judge, and
nothing there waits for an answer.

Everywhere else read `${CLAUDE_SKILL_DIR}/checks.md` before step 2.

1. **Target**: the staging index before a commit; a given `<ref>` or
   `<a>..<b>`; else the index if non-empty, else `HEAD`.
2. **Fast exit**: nothing in scope: report `advocate: nothing
   licence-relevant in <target>`, proceed.
3. **Project licence**: read every declaration.
4. **Checks**: apply all seven; grade blocker, finding or note.
5. **Blockers stop the commit** once hardened by `kvb-think-dialectic`;
   wait for the operator. Findings and notes never do.
6. **Output**: the line, table and verdict of `checks.md`, then the
   `kvb-check-score` block; shared rules:
   `${CLAUDE_SKILL_DIR}/../kvb-check-confidence/chain.md`.
