# 474 - A Row Shows What It Waits For

## User Story

As the operator, I want a row that waits for GitHub to show how far GitHub is, so that I do
not take it for a hanging one.

Evidence: on 2026-12-24 a row that waited for the checks of a pull request showed a clock of
4:27 hours and nothing else. The operator took it for a hanging job.

## Decisions (operator-confirmed 2026-12-25, decision 5a6afc1065288890, asked and checked by the coordinator)

1. **Numbers and a link**: such a row shows how many jobs are green, how many run and how
   many are red, and it links to the run. Rejected: only the words "waits for GitHub" with a
   link, which say nothing about how far it is.

## Decisions of the agent (operator-confirmed 2026-12-26, answer `a82d638a9dda6a29`; do not re-litigate)

1. **The sign of 469 names the place**: the line `KVB-WAITS` carries the address of a run or
   of a pull request. A line without an address shows its own words, as today.
2. **Nobody asks GitHub twice**: the numbers come from the sync the host already runs for
   the hub. They carry their age. Rejected: a request per open page, as several browsers
   would ask at the same time and use up the limit of the account.
3. **A red job does not end the row**: the row decides that itself. The card only shows it.
4. **The clock stays, but smaller**: it counts from the moment the row began to wait and
   stands behind the numbers.

## Approach

```mermaid
flowchart TD
    W1["⏳ Row prints KVB-WAITS and an address"] --> W2{"🔗 A run or a pull request on GitHub?"}
    W2 -- "🔴 no" --> W3["📝 Show the words of the row"]
    W2 -- "🟢 yes" --> W4["🔄 The sync of the host counts the jobs"]
    W4 --> W5["🟢 green, 🔵 running, 🔴 red, link and age"]
    W5 --> W6{"📝 A line that is no waiting line?"}
    W6 -- "🔴 no" --> W4
    W6 -- "🟢 yes" --> W7["▶️ The row shows its output again"]
```

## Acceptance Criteria

- [x] A row whose newest line is `KVB-WAITS` and the address of a run shows the number of green, running and red jobs of that run.
- [x] The same line with the address of a pull request shows the numbers of the checks on its newest commit.
- [x] The numbers link to the run or the pull request in a new tab.
- [x] Next to the numbers stands how old they are; when GitHub gave no answer, the old numbers stay and their age grows.
- [x] Two open browsers cause no more requests to GitHub than one.
- [x] A line without an address, or with one that is not on github.com, shows its words without a link.
- [x] The words of the row are shown as text: markup in them has no effect.
- [x] A repeated waiting line keeps the numbers; after the first other line of the row they are gone.

### Tests

- Unit:
  - [x] which addresses count, the numbers from a stored answer of GitHub, the age: `tests/test_hub_queue_awaits.py`, `tests/test_hub_queue_waits.py`.
- Integration:
  - [x] a real row in the runner that waits, then goes on; a sync without an answer in between: `tests/test_hub_queue_awaits.py`.
- E2E:
  - [x] the numbers, the link and the age on the page of the rows, on a wide and a narrow screen: `tests/e2e/test_row_need_waits_e2e.py`.
