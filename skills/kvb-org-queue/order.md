# Queue order and grant

Every 20 s one waiting hold evaluates the queue for all, locked, by the rules
below. It wakes the hold whose job may start, which looks once more and
starts its own job only; the others read the result. Once the evaluating hold
ends or is killed, the next one that polls takes over. Each job is judged by
the cores its own hold may use, whichever hold evaluates.

1. Hotfixes first, then the register rank (`rasci.py show`), one place
   earlier per whole hour waited, then arrival; an open `after` task holds a
   job. Main first needs Main in `rasci.py agents` (else no tiebreak); a job
   aged an hour still passes Main's.
2. A job waits at disk stage stop or critical, at warn when it needs disk,
   at memory stage stop, during a radio-silence mayday, while a
   configured `slot_limits` cap of its kind is reached,
   or behind an earlier job of its worktree, compose stack
   or `INFINITO_INSTANCE` slot; a job passes one that can never start, a
   light job one awaiting only the machine, a hotfix all but hotfixes and
   running jobs; `exclusive_kinds` run
   only beside `light_kinds`.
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
