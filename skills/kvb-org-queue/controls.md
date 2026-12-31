# Queue controls

The operator steers the queue from the hub's Controls tab Queue; agents never
run these commands.

## Start now

`queue.py override <id> [--mode flexible|absolute]` marks a waiting job,
flexible by default. Flexible, it leads the order and starts at its next
poll while the band, its slots and the disk allow; otherwise it reserves
its room like a head (`reserved for <id>`). Absolute, its next poll grants
it ahead of rank, past the utilization band, slot limits, reservations and
`after` waits, while the live guard (`load_limits` CPU and RAM), the memory
stage, radio silence, the disk stage and floor, a running job of its
worktree, stack or slot and, beside another absolute job, the band's high
allow; otherwise its reason starts with `override held by`. Its history row
records `override: true`. An unknown or running id exits 2.

## Priority

`queue.py priority set [--agent A] [--kind K] [--subkind S] --mode
absolute|flexible|normal` writes a rule into `priority_rules`, in place of
the rule with the same matchers; `priority rm` with the same matchers drops
it, `priority list [--json]` prints every rule. A rule without a matcher or
a subkind without its kind exits 2.

- A job's own mode (Start now) beats every rule; otherwise the most
  specific matching rule decides (a subkind counts as kind plus subkind),
  the strictest on a tie. `list --json` shows each job's `priority`:
  `{mode, rule}`, rule `job` for its own mode.
- Absolute: the job starts like an absolute Start now, first but not
  alone: its footprint counts against the band, and every other job starts
  beside it while the band has room. Only `exclusive_kinds` run alone.
- Flexible: the job leads the order, behind the hotfixes, and reserves its
  footprint; other jobs backfill the band beside it.
- A config still holding `priority_agents` is ported once: Skills becomes
  flexible, every other name absolute.

## Move

`queue.py move <id> --before <other>` pins a waiting job right before another
waiting job of its band (`class` in `list --json`); a move across bands
exits 2, and no job lands above a `--hotfix` job. Until it starts, the job
stays ahead of `<other>` and of every job that stood behind it at the move,
also after `<other>` started or was cancelled; a job that joins later ranks
as ever.

## Cancel

`queue.py cancel <id> --operator --reason <text>` removes a waiting job of
any session and sends its agent the radio call `Operator cancelled queue job
<id> (<command>): <reason>`; its `hold` exits 3 at its next poll. An empty reason
exits 2. So does a running job: it is never cut short while its session lives.
Once its session is gone, nobody else can end it: `cancel` then marks the running
job, and its hold ends it with all its processes at its next poll.

## Learnings and settings

`queue.py learned --json` prints per kind the runs, shares, slot limit and
caps, per signature the learned values, the settings and the last 20 history
rows; it writes nothing. `late_waits` compares the share of jobs that waited
more than 10 minutes in the 30 days before the first start in the short lane
(`order.md`) with the share since, from a day after it; parked time counts
not.

`queue.py config set <key> <value>` changes one of `budget_percent.ram|cpu`,
`load_limits.cpu_percent|mem_percent|sample_seconds|band_low|band_high|light_nice|core_ceiling|core_floor`
(band_low below band_high, light_nice a whole level from 1 to 19,
core_ceiling a percentage of the cores up to 100, core_floor whole cores
from 1; every grant reads both),
`slot_limits.<kind>` and `ram_cap_percent.<kind>` (a kind of
`slot_need_gb`). A bad value exits 2 and leaves the file byte-identical; a
good one rewrites the file atomically, every other key kept.

## Hub path

The hub stages the changes and one passkey signs the batch; the host runner
(`--queue`) runs each as `queue.py <argv>` and refuses every other argv. The
hub reads the config through a read-only mount and never writes it.
