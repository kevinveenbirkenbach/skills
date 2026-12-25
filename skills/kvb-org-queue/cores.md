# Cores of a queue job

- **Span.** Each kind has a core span min..max (`scripts/corespan.py`:
  `quality-high` 12..16, `swarm` and `gui-dind` 4..12, `iteration` and
  `docker` 2..8, `test` 1..8, unlisted kinds 1..4). `queue.py overrides set
  <scope> --cores-min N --cores-max N` sets it per kind, subkind or
  `--job`; `--cpus <N>` caps the max at N. Everything is clamped to the pin
  budget (`load_limits.core_ceiling`, default 85 % of the cores, at least
  `core_floor`, default 2), so a floor never waits forever.
- **Grant.** A job starts only once its min budget cores are free past the
  floor kept for a job ahead that waits on cores alone; a light kind shares
  cores instead of waiting. It runs pinned to the free ones up to its max,
  never shared with another job.
- **Widen and shrink.** While it runs, each tick widens it toward its max
  as cores free up, leaving a waiting job's min free. The first job in line
  short only of cores shrinks running jobs toward their own min, the
  largest surplus first, and starts in the same pass. An `operator` row
  gives back its last core too and shares the ones it ran on until it
  widens again: it pushes, merges or waits for GitHub, and what is heavy
  holds a place of its own. Every tick moves each
  thread of the job's tree that is outside its stored pin onto it; a
  narrower pin a subprocess set stays.
- **Load.** Held cores count at the larger of their measured busy share
  and the job's learned share per core (the `cpu_share` of its signature),
  or at the measurement alone while the signature has fewer than
  `MIN_RUNS` rows; a job granted
  less than `ramp_seconds` ago books its learned CPU (an unlearned kind one
  core) on top, for queue grants and `watch.py admit` alike.
- **Known limit.** `INFINITO_WORKER_CPU`, `OMP_NUM_THREADS`,
  `OPENBLAS_NUM_THREADS` and `PYTEST_XDIST_AUTO_NUM_WORKERS` hold the span
  max, so worker pools size to the most cores the job may hold: below it,
  started on its min or shrunk, a job time-slices its workers on its pin
  and spreads as each tick widens it. Work a container daemon runs for the
  job escapes the pin.
