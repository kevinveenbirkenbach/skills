# Cloud session

`CLAUDE_CODE_REMOTE=true`: no transcripts, register or queue of other
sessions, and nobody confirms. This file replaces the evidence of step 2,
step 4, and in step 5 the queue, other repositories and "uncommitted".

- **Scope**: skills this repository tracks (`git ls-files`); an installed
  copy or another repository's skill is only named in the report.
- **Evidence**: how many skills and documents spell the same step out
  (`grep -rn`), how often `git log -S` shows it corrected, and what running
  it by hand costs you now.
- **Pick** the one candidate with the strongest evidence and write it; the
  others stay in the table as `later`. Extend a script the skill already has,
  then one of the skill whose job it is, before adding one. A step that is one
  command with a readable result stays prose: the call would be no shorter.
- **Same result**: before the prose goes, run the old commands and the new
  script on the same input and compare the output. The test runs directly
  (`python3 -m pytest -q <file>` or `python3 -m unittest`), first red with
  the new code taken out, then green.
- **Write, measure, test, prove, commit, push**: on your branch, measured
  with `skills/kvb-check-efficiency/scripts/tokens.py`, proven by a fresh
  subagent that calls the script from the new text, as **Change** in
  `kvb-skill-tune/cloud.md` says (beside this folder, else below `skills/` of
  the repository).
- **Ask** what the owner may want otherwise: `cloud-agent ask --way "<what
  you took>; undo: git revert <sha>" "<question>"`. It returns at once; go
  on. A new dependency or language is not taken, only asked.
