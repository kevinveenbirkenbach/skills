# Cloud session

`CLAUDE_CODE_REMOTE=true`: the owner's home and memory are not here, and
nobody ticks a scope. This file replaces steps 1 and 4.

- **Scope**: the skills this repository tracks: those the brief names, else
  the longest (`python3 scripts/budget.py --repo . --top 5`, or `wc -w`), at
  most three per run. Never `~/.claude`, `~/.agents` or a memory;
  `memory.md` has no use here.
- **Doctor**: step 2 unchanged. Check every path, script and skill a text
  names with `git ls-files` before you keep or cut the line.
- **Delete**: a dead line goes. A whole skill stays; ask with `cloud-agent
  ask --operator delete --way "kept" "Delete <skill>? <evidence>"`.
- **Compact** one skill at a time, in place, from a clean tree.
- **Write, measure, prove, commit**: one commit per skill on your branch,
  measured with `tokens.py`, proven by a fresh subagent that gets the
  shorter text and still does the right thing, as the **Change** section of
  `${CLAUDE_SKILL_DIR}/../kvb-skill-tune/cloud.md` says.
- **Check yourself** before the proof: list every rule, trigger, exit code
  and command of the old text (`git show <base>:<file>`) and find each in the
  new one; what is missing was cut on purpose, with a reason, or comes back.
- **Report** per file: lines, characters and tokens before and after, what
  was cut, the proof.
