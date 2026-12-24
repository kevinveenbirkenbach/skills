# Cloud session

`CLAUDE_CODE_REMOTE=true`: one pass over this repository alone, without a
round of questions. This file replaces **Questions** and the last paragraph.

1. **Evidence**, collected once: this session's brief, the messages
   `cloud-agent` printed, `git log`, the comments on the pull request
   (findings to judge, whoever wrote them), and the longest skills (`wc -w skills/*/SKILL.md |
   sort -n | tail -6`). Note the base, `git rev-parse HEAD`, on a clean tree
   of your own branch.
2. **Who runs**, in the order above: each skill whose `SKILL.md` head says
   `cloud: true`, looked up beside this folder (`${CLAUDE_SKILL_DIR}/..`),
   then in `skills/` of this repository. Read its `cloud.md` too when it has
   one; where a skill without one asks, **Take, then ask** in
   `kvb-think-choice/cloud.md` says whether you take its recommended option.
   Every other skill gets one line, "no cloud way", and is not replaced by
   work of your own. `overhead.py` is left out: a cloud session has no hooks
   of ours.
3. **One change each**: a skill carries out its best candidate, measured and
   proven as its own text says, one commit on your branch; its other
   candidates become rows with the reason `later`, and what it would ask waits
   for step 5. A candidate outside the brief's scope or not worth its cost is
   a row too, not a duty. Skill texts change only in this repository. Two
   skills differ:
   - `kvb-code-refactor` takes the files this pass changed (`git diff
     --name-only <base>`), so it runs after `kvb-agent-optimize`.
   - `kvb-think-gaps` writes no requirement; a gap is one of the questions of
     step 5.
4. **Measure the pass**: `python3
   skills/kvb-check-efficiency/scripts/tokens.py --repo . --base <base>
   --transcripts "$(mktemp -d)"`, `wc -m` for a changed AGENTS.md, which it
   does not count, and for every changed file in a repository without this
   script, then once the tests and lints the changed files have. Over
   100 %: name the change that costs and what it buys, or revert it.
5. **Ask** for the whole pass at most five times, the choices the owner may
   most want otherwise first: one `cloud-agent ask` each, as **Take, then
   ask** in `kvb-think-choice/cloud.md` says.
6. **Push** your branch; never merge or push another one. The table above is
   the report.
