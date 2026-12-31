# Forecast: input, answers and how the numbers come about

## Input

One JSON object. Times are ISO 8601 with an offset, cut to the second. An
optional field may be left out or `null`. A field the program does
not know is refused, and so is a mail address: the budget has a label its
owner picks, never an account, an address or a login.

```json
{
  "now": "2026-12-27T18:00:00Z",
  "budget": {"label": "week one", "period_hours": 168, "other_use": true, "start": {"name": "made-up", "as_of": "2026-12-20T00:00:00Z", "kinds": {"build": {"middle": 2, "low_quarter": 1, "high_quarter": 4, "cases": 30}}}},
  "model": "two",
  "places": 4,
  "tasks": [{"id": "own-postgres", "kind": "build", "repository": "owner/name", "minutes": 74, "tokens": 1800000, "ended": "2026-12-27T16:05:00Z", "model": "two"}],
  "readings": [{"time": "2026-12-27T17:40:00Z", "percent": 41, "refill": "2026-12-30T09:00:00Z"}],
  "planned": [{"id": "gate-map", "kind": "join", "repository": "owner/name", "started": "2026-12-27T17:10:00Z", "release": "v0.5.0", "click": true}],
  "goal": {"percent": 96, "low": 94, "high": 98},
  "releases": [{"id": "v0.4.0", "ready": "2026-12-26T09:00:00Z", "released": "2026-12-26T15:30:00Z"}],
  "clicks": [{"id": "card-12", "since": "2026-12-27T15:00:00Z"}],
  "promised": [],
  "errors": []
}
```

| Field | Meaning |
| ----- | ------- |
| `now` | The time the forecast is made for. The program never reads the clock. |
| `budget.other_use` | `true` when something besides the listed tasks uses the budget. `false` lets the tasks carry every rise. |
| `budget.start` | Optional: numbers to start with, measured on a budget of that size: per kind the percent one task took, as middle and quarters, and how many tasks were counted. They count from `as_of` on. Shares of a person stay in the input on their own computer, never in a repository. |
| `model` | Optional: the model new tasks run with. The program knows none by itself. |
| `tasks[].model` | Optional: the model a task ran with. A kind with five finished tasks of `model` counts those alone, every other kind all. A task without it counts as an old one. |
| `kind` | A word such as `build`; `build.role` is a narrower kind of `build`. |
| `tokens` | `null` when nobody counted them, never a guess. |
| `planned` | In the order the tasks start. `started` marks one that works already; those count first, wherever they stand, and in any case. |
| `planned[].release` | Optional: the release that waits for the task. |
| `planned[].click` | Optional: `true` when its result waits for a click of the owner. |
| `goal` | Only for the question `goal`. |
| `releases` | Optional: when the last task of a release had ended (`ready`) and when it came out. Without `released` it is ready and not out yet. |
| `clicks` | Optional: work that waits only for a click of the owner, and since when. |
| `promised` | Written by `learn`: the range on record per release. |
| `errors` | Written by `learn`. |

## Where a number comes from

1. **One task.** The cases are the finished tasks of the kind in the same
   repository. With fewer than five of them the kind in every repository
   counts, then each wider kind, then all kinds; the answer names the step
   and the kinds that had too few. On each step own cases go before the start
   numbers. Fewer than five in all: `not enough data`.
2. **Middle and range.** The middle is the median. With 19 cases or more the
   range goes from the case on rank 5 of 100 to the one on rank 95; with
   fewer the outer cases do not reach 90 of 100, and the range is the one of
   Student's t for one more case. Both on a logarithmic scale, since minutes
   and tokens never fall below zero and spread upwards.
3. **Percent of a token.** Two readings without a refill between them are a
   stretch. Over all stretches the program looks for the two rates, percent
   per token and percent of other use per minute, that explain the rises best
   (least squares). It needs five stretches. From the same stretches it learns
   which share of its use a task spends in its first 25 minutes, reading the
   repository; the rest spreads evenly over its run. The share is 0
   until it is larger than twice its standard error.
4. **A list.** 2001 courses of the plan are drawn with a fixed seed. A
   waiting task takes the first place that gets free. The other use goes on
   as it was measured, from a random point of its record. Two errors are the
   same for every task of a course, as they do not cancel out over a long
   list: how well the cases tell the middle of a kind, and how well the
   readings tell both rates.
5. **The refill.** At the refill the budget starts at 0. `next_hours` looks
   24 hours ahead, `until_refill` to the end of the period.
6. **A release** comes out after its last planned task, as long later as the
   measured releases took from there, and never before now. With fewer than
   five of them: `not enough data`. One that is out shows its measured time.
7. **The goal.** The tasks that work already count in any case. `fit` is the
   largest number of waiting tasks, in their order, after which the budget
   keeps to the goal while the other use goes on; a task that starts behind
   the refill does not fit. `fit_without_other` says the same for other use
   that stops now. `starts` is the number to start: the middle of `fit`, or
   as many fewer as it takes to pass the upper end of the goal in at most 5
   of 100 cases; `budget_then` is the budget after those. `other_stops` is the last moment for the other use at
   which all planned tasks still fit, or `not all fit` when they do not even
   without it.
8. **Age.** A number is as old as the newest entry of its oldest source.

## What it warns of

`list` ends with `notes`, one per cause. A cause keeps its words as long as it
lasts, so whoever shows the notes knows which one is new.

| Note | When |
| ---- | ---- |
| `budget` | The middle forecast reaches 100 percent before the refill. |
| `release` | The middle forecast of a release has left its range on record. `learn` then puts the new range on record. |
| `task` | A running task takes longer than 90 of 100 finished ones; `basis` names them, as in 1. |
| `click` | Work waits only for a click of the owner. |

## How the range follows from the error

`learn` stores one error per finished task (minutes and tokens) and per
reading (level of the budget). The forecast it compares with is the one that
stood when the task started, or at the reading before, made from nothing
newer. A reading waits until every task before it has ended, for only then
the tokens are known. `learn` stores nothing when somebody else has changed
the file meanwhile.

- **Score**: how far the result lay from the middle, divided by how far the
  range reached on that side. 1 is a result at the edge of the range. A
  reading is a whole number, so a miss within one point counts as none. A
  miss of a range without width has no score.
- **Factor**: the score that 90 of 100 stored errors do not exceed, the next
  one counted as a miss, over the last 100 errors. Nine errors are the fewest
  that can say so; until then the factor is 1, and it never falls below 1.
- **Range**: both sides grow by the factor. Misses widen the next range, and
  it gets narrower again as they leave the last 100.

## What it does not know

- Minutes and tokens of a task are drawn apart from each other.
- A list that uses up its budget waits for the refill in real life; `end`
  leaves that wait out, and `used_up` says how likely it is.
- The other use is taken from its record. A record shorter than a day does
  not know the night.
- Where between two whole points the budget stands. The range of a level leaves
  that rounding out, so `budget_now` does not hold 90 of 100: in a trial with
  made-up lists it held the exact level in 62 to 78 of 100 cases. One point
  wider on each side it held all 325.
- A token counts the same in every kind of task, and so does the share of the
  start.
- Whether a label is the name of a person. It refuses an address by its form;
  the owner picks a label that names nobody.
- The error of a release is not stored: its range grows only with the minutes
  of its tasks.
