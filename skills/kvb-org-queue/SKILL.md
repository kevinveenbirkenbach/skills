---
name: kvb-org-queue
description: >
  Queue heavy jobs (gate, deploy, build, swarm) without the chair: hotfix,
  then rank; FIFO per worktree.
---

`${CLAUDE_SKILL_DIR}/scripts/queue.py` is one queue all waiting agents
evaluate alike, never the chair.

## Run a heavy job

```bash
queue.py hold --kind <kind> --task <register task> -- <command>
```

Background it and end the turn; hold runs the command on grant, exiting with
its code. Its output still reaches you and also lands in the job log
`<council>/logs/<id>-<ns>.log` (0600, last 20 MB), which the hub's task
sheet streams after a passkey; the queue cleanup removes it.

- `<kind>`: a key of `slot_need_gb` in `~/.claude/agents-council/config.json`.
- `<register task>`: your open `kvb-org-rasci` task; its rank places you.
- `--hotfix <slug>`: the job proves the register row `hotfix/<slug>`
  (`kvb-git-hotfix`) and goes first.
- `--need-gb <N>` overrides learned disk need; `--cpus <N>` overrides the
  learned CPU share with N cores.
- `--max-gb <N>` caps the job tree's RAM: past it hold ends the tree, exits
  137 and logs `capped`; the peak is learned. `--seed-gb <N>` books N GiB
  until then (`learning.md`).
- A granted job, a job alone too, runs pinned to its booked cores but at
  most the band's headroom (band high less the CPU load), never above
  `load_limits.core_ceiling` (default 85 % of the cores) nor below
  `core_floor` (default 2), never shared with another job, with
  `INFINITO_WORKER_CPU`, `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS` and
  `PYTEST_XDIST_AUTO_NUM_WORKERS` set to that count and `KVB_QUEUE_JOB`
  to its id; work a container daemon runs for it escapes the pin. Each poll appends its load line to
  `<council>/load-history.jsonl`. While it runs, its cores count as fully
  busy: no queued job or `watch.py admit` starts past the band high.
- The Bash call's description becomes the job's hub title; describe it well.
- Start hold in the job's worktree: its git toplevel is the workdir. Other
  runtimes add `--session <id>`.
- In a worktree the command stays `gate.py run|hold` (`kvb-check-gate`):
  `queue.py hold ... -- python3 <gate.py> run ...`.

Light runs (`kvb-org-organize` Capacity) self-admit; anything else goes
through hold with kind `test`, and a light kind refuses it. The `gate` hook
(`lightgate.py`) holds light runs and Agent spawns to the band: denied at the
upper edge, at nice `load_limits.light_nice` (default 19) above the lower.

## Order and grant

Every 20 s each waiting hold evaluates the queue, locked: hotfixes first,
then absolute and flexible priority jobs (`controls.md` Priority), then the
register rank. Read `order.md` before explaining a position or wait
reason, or changing an order rule.

## History and learning

Finished jobs teach disk need and footprints via
`queue-history.jsonl`; read `learning.md` before changing a seed or limit.

## Inspect and cancel

```bash
queue.py list [--json]
queue.py history
queue.py cancel <id>
```

`list`: position, ETA, reason (`--json`: trace); its head line's `outside
<n> %` is host CPU over the load window less the running jobs' trees,
load the queue does not control; `history`: learned values;
`cancel`: drops your job. Operator commands: `controls.md`.

## Rules

- Never ask the chair for a slot or announce a grant; it handles only a
  stuck queue or hung job (`capacity.md`, `kvb-org-organize`).
- Only the operator, a `kvb-git-hotfix` gate void, or hold after 60 minutes
  of tree standstill (exit 124) or past `--max-gb` (exit 137) cut a job short. `kvb-org-queue-cleanup`
  deletes only entries whose lock no living process holds.
- With `queue_enforce: true`, the `block` hook (PreToolUse on Bash) refuses
  `heavy_commands`, image builds, `make install|test*|quality*|verify-*`,
  tests beyond one unit file and `gate.py run|hold` outside `queue.py hold`.
- Without the config, hold exits 2: tell the operator, ask the chair.
  Holds reread it each poll, keeping the last good one.
