# Queue history and learning

Every finished job appends a row (signature such as `<repo>: make <target>`,
kind, minutes, disk, RAM and CPU) to `queue-history.jsonl`; the
`kvb-org-organize` watch hook keeps it across reboots. The row of a run
hold ended for standing still (exit 124, a `hung` probe) teaches nothing.
Each row also carries the job's own process tree: `tree_rss_max` (peak
resident bytes), `tree_cpu_s`, and as shares of the host `tree_ram` and
`tree_cpu`; every share below is learned from those, and from the host-wide
peak minus the load at the grant only where they are missing (older rows, a
tree that hands work to docker, podman or ssh), since other agents' load
inflates that delta (requirement 267).

The job that just ended learns for all and leaves `queue-learned.json`
beside the queue; a waiting job reads that lesson, at most a minute behind,
and no pass ever learns under the queue's lock (requirement 429).

From the last 30 days, once 5 runs exist:

- per job, the disk need is p90 disk taken plus 1 GB over the runs of its
  signature and kind; until 5 exist there, the largest such need its
  signature and the command's older signature learned over every kind;
- per kind, the reported slot limit is how many p90 RAM and median CPU
  shares fit between the median load at the grant and `load_limits`, at
  least 1, plus one per latest run that used less than its booking (a run
  above it ends that streak), up to the `slot_limits` cap; it blocks
  nothing, the utilization band admits;
- per job, the footprint is its signature's share over the runs of its
  kind, the p95 of the peak RAM and CPU taken times its margin; until 5
  exist there, the largest of its kind's share and what its signature and
  the command's older signature learned over every kind; a review learns
  from the runs of its own subkind (`review/<size bucket>`, with `-quality`
  behind it when the scan runs) only, once 5 of its signature exist there
  (requirement 417), and never books more RAM than its `--max-gb`; a run
  the RAM floor stopped teaches nothing (requirement 428);
- per signature and resource, the margin starts at 1.0 and after each run is
  multiplied by the ratio of what it took of that resource to what its grant
  booked (`predicted` on the row), so it grows by an overshoot and shrinks
  by an undershoot alike, always 1.0 to 2.0, and a CPU overshoot never
  raises the RAM one (requirement 428);
  a job books the margin of its own kind's runs only, so a test run never
  raises a review's; while a waiting job's RAM at its full margin never
  fits under the live guard even with the queue empty (each active job
  counted at the larger of its booking and its resident size), its RAM
  margin steps down to 1.0 over `policy.drain_after_minutes`, never below
  its p95; the eased margin only lets it past the band and the live
  guard, the review RAM floor and the swap line keep its full one, its
  grant books the full one, and the marks go once it fits, runs or
  polls again after silence; its
  reason then ends in `never fits even with the queue empty`, and for 5
  minutes after the last such pass a plain load reason of the same job
  keeps that ending (`... never fits even with the queue empty 30 s
  ago`), so the queue never drains for a head flipping between the two;
- per run, one that used less than its booking on RAM and CPU steps the
  AIMD target up by 2 points, at most to the band's upper limit; pressure
  still drops it at once, and the memory stage, the disk floor and the live
  guard block grants whatever was learned.

A running job whose tree's resident peak stood for three polls is settled:
it stops reserving its ramp share; one with a docker, podman or ssh member
never settles early. While the queue drains for a head that cannot fit, a
job behind it that only takes band room still starts when it leaves the
head's RAM free or its learned minutes end before the first running job's,
until the head has waited an hour since the queue first drained for it.

A job of a kind outside `light_kinds` never books less than the queue before
the per-kind learning: at least the share its older signature learned over
every kind, else its kind's, and at least that signature's disk need once
learned. Only light kinds learn lower, and a review whose subkind learned
its signature, which books that subkind's share alone.

A pytest or unittest signature counts what the run names and its xdist
workers (`pytest files=1`, `pytest paths=2 workers=auto`), so one test file
never learns from a suite; the older signature is `<repo>: <command
signature>`, which older rows carry. A granted job keeps the footprint it
was granted on.

Until then the seeds hold: `slot_need_gb[kind]` for disk (an operator row
books what its kind learned, as its script is nearly always new), the whole
`budget_percent` as footprint. `hold --seed-gb N` books N GiB of RAM in
place of a learned kind's share until the command's signature has
`history.MIN_RUNS` runs of its own under that kind; a kind nothing learned
yet still books `budget_percent`.
The optional `slot_limits {kind: N}` is the operator's hard cap per kind.
The optional `ram_cap_percent {kind: percent}` caps the RAM share a job of
that kind books, its footprint, its ceiling and its `--seed-gb`, while the
learned shares and the history rows stay raw; keep it truthful by limiting
the job's own memory to that share, such as a container memory limit. A
waiting hold keeps the code it loaded: hold it again after an install so it
books with the cap.
