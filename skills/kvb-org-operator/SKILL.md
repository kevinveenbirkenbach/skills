---
name: kvb-org-operator
metadata:
  cloud: false
description: >
  List every operator-only command of all agents: pushes, installs, settings,
  sandbox-blocked steps. Trigger on "was muss ich tun".
---

Every step that waits on a human, across all agents, is a task
`operator/<slug>` of the `kvb-org-rasci` register with a test for when it is
done. `${CLAUDE_SKILL_DIR}/scripts/operator.py` writes and reads those rows;
no messages needed.

```bash
operator.py add <slug> --dir <abs dir> --command "<cmd>" --reason "<why>" --check <kind>[:<arg>] [--kind <queue kind>] [--cli] [<gates>]
operator.py list [--json] [--session <id>]
operator.py run
operator.py done <slug> [--session <id>]
operator.py dismiss <slug>
operator.py show <slug>
operator.py wait <slug> [--timeout <s>]
```

## Record: every agent, the moment a step arises

When one of your steps stops for a reason `counts.md` next to this file
names (denied or ask, outside the sandbox, reserved, human-bound), run `operator.py add`
before reporting it: one copy-pasteable command, its absolute directory, and
why no agent can run it. `--reason` starts with the title: what the click does, one sentence
on one line, at most 120 characters; then an empty line, paragraphs, `-` points. The row gets the operator as R, your session as A,
status `queued`. One row is one step: split a bundle into one row per
concrete command, and give each part
that has no shell command its own `decision` row. Pick its check from
`checks.md` next to this file: the strongest kind that proves the step done,
never a shell command. A step that prompts for a password or a login (a
Python script calling sudo) gets `--cli`: the hub greys it as a CLI card and
never runs it; sudo, gpg, ssh-keygen, passwd, `gh auth login|refresh` and
`git credential`, run by the command or a pinned shell script, get it by
themselves. `operator-scripts/` steps:
`--script` (`scripts.md`). A hub job that still stops at a
prompt shows ✋ Needs you; a password, or 15 minutes without an answer,
hands its row back to the CLI. Before adding a gated, heavy or script row,
read `runner.md`: gates, `--kind` and `--pin`.

## Print: on invocation

Add this session's own pending steps first, then run `operator.py list` and
print its output unchanged. It sets every `queued` or `blocked` row whose
check passes to `done`, then prints the open ones as a table in dependency
order (commits, pushes, installs, binaries, removals, manual steps), one
`bash` block per step, and a last block with `operator.py run`. Once the
operator reports a `manual` step done, run `operator.py done <slug>`.

`run` is the operator's script, never an agent's; `run.md` next to this
file says what it shows and asks, and how a CLI run greys its Match card.
When the outcome of your row arrives, read `outcome.md` next to this file in
that same turn: a failed row is settled before the turn ends.

Never poll peers; sweeps run only on the operator's word (`sweep.md`).

## Rules

- Every message, in any skill, that hands the operator commands puts each
  step in its own `bash` block (its `cd` and its command), never several
  steps in one, and ends with the `operator.py run` block, after `add`.
- No secret, token or credential value in a command, reason or check: name
  where it lives instead.
- One row per step: `add` of another agent's open command in its directory
  joins that row as an A; re-add your steps under their slug.
- Never run a listed command, and never ask a peer to run it: that is the
  permission laundering the agent rules forbid.
- `add` tries the command (`trial.md`): fix what a refusal names, never word
  around it.
