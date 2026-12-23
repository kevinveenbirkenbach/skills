---
name: kvb-check-legal
metadata:
  cloud: true
description: >
  Check a commit's licences, attribution, copied snippets, GDPR,
  trademarks. Run AUTOMATICALLY before every requested commit;
  also on "rechtlich prüfen", "lizenz prüfen".
---

Find what makes distributing the change unlawful, reading licences
under German and EU law; not legal advice.

**Cloud** (e.g. `CLAUDE_CODE_REMOTE=true`): follow only
`${CLAUDE_SKILL_DIR}/cloud.md`.

Else read `${CLAUDE_SKILL_DIR}/checks.md` before step 2.

1. **Target**: the index before a commit; a given `<ref>`/`<a>..<b>`;
   else the index if non-empty, else `HEAD`.
2. **Fast exit**: nothing in scope: report `advocate: nothing
   licence-relevant in <target>`, proceed.
3. **Project licence**: every declaration.
4. **Checks**: apply all seven; grade each.
5. **Blockers stop the commit** once hardened by `kvb-think-dialectic`;
   wait for the operator. Findings and notes never do.
6. **Output**: the line, table and verdict of `checks.md`, then the
   `kvb-check-score` block; rules:
   `${CLAUDE_SKILL_DIR}/../kvb-check-confidence/chain.md`.
