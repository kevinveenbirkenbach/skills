# Cloud session

`CLAUDE_CODE_REMOTE=true`: no code index, no service and no install, and
nobody picks. Only the text of the instructions of this repository gets
better. This file replaces step 2, the graph lines and the prompt audit of
step 3, and step 4.

1. **Inventory**: step 1. The rows `index-pointer`, `index-binary`,
   `auto-index` and `snapshot` need no action. The scope is AGENTS.md, every
   file a `drift` row names and what AGENTS.md links to.
2. **Check every rule** by searching and reading, never from memory: each
   path, command, make target, file and flag it names is there (`git
   ls-files`, `grep -n`, the Makefile), no rule stands twice, none
   contradicts another, every dead link has a target or goes.
3. **Repair** on your branch, one commit per kind of finding, and one of its
   own, last, for each repair you ask about, so a revert takes back only that:
   - stale: what the tree shows today; cut it when nothing is left;
   - duplicate: the more exact sentence stays;
   - contradiction: what the code and the CI do today stays, and you ask;
   - runtime file: rules AGENTS.md lacks move into it, then the file goes;
     this deletion is taken, its rules live on.

   A rule on security, tests or approvals is never weakened, only asked
   about. What AGENTS.md says about the graph stays, the laptop has one; add
   nothing about an index.
4. **Measure** before and after: `wc -m` over the instruction files, four
   characters are about one token.
5. **Prove** in a throwaway clone without a remote, nothing sent or asked
   outside it: a fresh subagent gets the new instructions and one small real
   task that needs a changed rule. Wrong result: repair the rule and prove
   again. Without a subagent tool, follow the new text yourself, and say so.
6. **Ask** per choice the owner may want otherwise: one `cloud-agent ask`, as
   **Take, then ask** in `kvb-think-choice/cloud.md` says (beside this
   folder, else below `skills/` of the repository).
7. **Push** your branch, the disk goes away with the session. Never merge or
   push another branch. The table of the skill is the report.
