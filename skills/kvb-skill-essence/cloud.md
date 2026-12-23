# Cloud session

`CLAUDE_CODE_REMOTE=true`: the owner's home and memory are not here, and
nobody ticks a scope. This file replaces steps 1 and 4.

- **Scope**: the skills this repository tracks: those the brief names, else
  the longest (`wc -w skills/*/SKILL.md | sort -n | tail -4`), at most three
  per run. Never `~/.claude`, `~/.agents` or a memory; `memory.md` has no use
  here.
- **Doctor**: step 2 unchanged. Check every path, script and skill a text
  names with `git ls-files` before you keep or cut the line; a skill the tree
  lacks may belong to the runtime.
- **Delete**: a dead line goes. A whole skill stays; ask with `--operator
  delete`, as **Take, then ask** in `kvb-think-choice/cloud.md` says.
- **Compact** one skill at a time, in place, from a clean tree. Only what
  step 3 lists may go, never a rule on security, tests or approvals; a rule
  that goes by it is named in the commit, every other rule stays.
- **Write, measure, test, prove, commit, push**: one commit per skill on
  your branch, measured with `skills/kvb-check-efficiency/scripts/tokens.py`,
  tests run directly, proven by a fresh subagent that gets the shorter text
  and still does the right thing, as **Change** in `kvb-skill-tune/cloud.md`
  says (beside this folder, else below `skills/` of the repository).
- **Check yourself** before the proof: list every rule, trigger, exit code
  and command of the old text (`git show <base>:<file>`) and find each in the
  new one; what is missing was cut on purpose, with a reason, or comes back.
- **Report** per file: lines, characters and tokens before and after, what
  was cut, the proof.
