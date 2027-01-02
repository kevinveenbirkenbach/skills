# Queue order and grant

Every 20 s one waiting hold evaluates the queue for all, locked, by the rules
below. It wakes the hold whose job may start, which looks once more and
starts its own job only; the others read the result. Once the evaluating hold
ends or is killed, the next one that polls takes over. Each job is judged by
the cores its own hold may use, whichever hold evaluates.

1. Absolute overrides and priority rules first, then flexible overrides,
   jumps and hotfixes, then the register rank (`rasci.py show`): the rank of
   the task's circle, of its agent in that circle, its prio, its WSJF; equals
   run first in, first out. Waiting moves no job: past `policy.warn_minutes`
   the hub warns the operator, who can jump it. An open `after` task holds a
   job. Main first needs Main in `rasci.py agents` (else no tiebreak).
2. A job waits at disk stage stop or critical, at warn when it needs disk,
   at memory stage stop, during a radio-silence mayday, while a
   configured `slot_limits` cap of its kind is reached,
   or behind an earlier job of its worktree, compose stack
   or `INFINITO_INSTANCE` slot; a job passes one that can never start, a
   light job one awaiting only the machine, a hotfix all but hotfixes and
   running jobs; `exclusive_kinds` run
   only beside `light_kinds`. No disk rule holds a hub row whose card showed
   a need of 0 (`operator.py add --need-gb 0`); every other limit does.
3. A job fits if its disk need keeps the stop threshold free and the load
   band and target admit it (alone always; `band.md` before changing a
   limit or reading a band, target or settles reason), and passes blocked
   jobs, but the head (a blocked hotfix, an exclusive job running jobs keep
   out, one stuck a minute or an hour old, or for other lines a Main job
   whose line runs or awaits the machine) only taking nothing it lacks, and
   only light while it is a hotfix, exclusive or held by queue load. Past a
   review the RAM floor holds, short jobs start, later reviews and long jobs
   wait; one that no ending job can help is no head and holds nobody back, a
   hotfix neither.
4. An unblocked job counts as granted for the jobs behind it. A hold that
   has not polled for a minute is skipped and keeps its place.
5. Every job, alone too, needs CPU, and RAM used plus what it and the
   running jobs may still take, below the live guard `load_limits`; outside load makes no
   head and holds no line.
6. A stall escalates itself (`ESCALATION` in queue.py).

## Short lane

A waiting job starts past every job before it when its command is short,
measured, never claimed (`shortlane.py`, requirement 454): the last three
runs of the same whole command line and kind, in any worktree of the
repository, each succeeded in under 60 s on at most one core and 1 GB of
their own process tree. One longer or larger run, a hung or a capped one
takes the lane away until three new ones prove it; a run past its minute is
never cut, only loses the lane.

- At most two run in the lane at once, each on one core that it shares and
  holds for nobody.
- The lane skips only the order: draining, reservations, an exclusive job
  that waits, the lower edge of the band. Everything else still holds a
  short job: the line of its worktree, stack or slot, a hotfix that could
  start, a barrier, a pause, `slot_limits`, a running exclusive job, disk,
  memory stage, radio silence, heat, swap, the settle window, the live
  guard, and the upper edge of the band, not overbooked, with one core and
  1 GB added.
- A job for which the operator's override books more CPU, RAM or cores
  than that waits its turn and counts as a longer one.
- No longer job starves. The lane closes while one would start were the
  lane empty: it starts once the at most two running ones end, about a
  minute later. For what no load shows (heat, swap), the lane also rests
  2 minutes after every 10 while a longer job waits, so one that only the
  short ones keep out starts within 12 minutes. A job in the lane that runs
  on past its minute counts from then on like any running job: the bound
  starts anew once it ends.

## Expected wait

A job that waits says first on stderr how long: `queue: expected wait 36
min: ...`, or `unknown` while a job ahead was never measured.

## Parked

A job that must wait for an event (a CI run, a review) is parked, so the
others pass it.
`queue.py park <id> --reason <event>` sets a waiting job aside: it holds no
line, reserves nothing and shows `parked: <event>` until `queue.py unpark
<id>` returns it to its old place. Only its own session parks it; a Start
now ends the parking.
