---
name: kvb-match
metadata:
  cloud: false
description: >
  Add finished stages as hub Match cards.
---

The operator decides every waiting commit and operator command as a card in
the hub's Match view under Tasks. The cards come from the hub's review queue
and the operator rows; this skill only adds to them and shows them.
`${CLAUDE_SKILL_DIR}/scripts/match.py` holds the steps.

1. Once a stage is finished, add it in the worktree. `<gate>` is `pass`
   when every gate the calling skill ran is green, else `fail`:

   ```bash
   python3 ${CLAUDE_SKILL_DIR}/scripts/match.py add --repo "$PWD" --title "<subject>" --score "<score line>" --gate <gate> --agent "<agent>" --message <message>
   ```

   `<message>` is a file holding the full commit message, which the card
   shows and `approval.py commit` commits. It prints `{"call", "path",
   "sha256"}`: send it with the MCP tool `call_prepared`, whose answer
   holds the review `id`. The card shows the patch and tree of that
   moment; change the stage afterwards and the card turns `stale`, so add it
   again.
2. An operator row's card shows the files its command names as they were
   when it appeared. After changing one, take it again:
   `match.py add --task <operator/slug>`.
3. `match.py list` prints every card and marks a commit card whose staged
   tree changed as stale in the hub; `match.py show <card>` prints its patch
   or its command with the payload files.
4. Check that the operator can see it: `match.py visible <id>` waits 30 s,
   then prints whether Match lists the card and `radio`. Radio the operator
   only when `radio` is `true` (listed, but no browser read Match for 60 s);
   `listed: false` means the card never arrived: send it again. Never ask
   the operator whether a card arrived.
5. The card carries its commit: the operator's one approval adds and runs
   `approval.py commit` on the hub, the card stays stamped APPROVED,
   RUNNING, DONE, and a radio call tells you the approval; the row's
   outcome reaches your session. Never add a commit row yourself:
   `operator.py add` refuses it.
