# 469 - A Waiting Row Frees Its Place

## User Story

As the operator, I want a row that only waits for GitHub to stop holding back the others,
so that what I approve starts at once.

Evidence: on 2026-12-24 at 05:30 UTC all eight places of the hub runner were taken by rows
that slept until the main branch of core is green. Every further click stayed queued, and
as the approval of a card ends 15 minutes after the click, those rows would have died
before they started.

## Decisions of the agent (not confirmed)

1. **The row says that it waits**: a line of output that begins with `KVB-WAITS` and a
   space, then what it waits for. While this is the newest line, its place among the eight
   is free, as for a row that waits for the operator (277). Its next other line takes the
   place back, even when all eight are taken then; what is heavy waits in the queue. A
   password or a yes that the line asks for goes first.
2. **No time limit, but an end**: a run on GitHub takes hours. The limit of 277 counts
   only for a question to the operator. The runner keeps at most 32 rows more than it has
   places.
3. **Rejected**: more places for all, as eight rows at work are what the machine bears;
   guessing from silence, as a hung row is silent too.

## Approach

```mermaid
flowchart TD
    R1["▶️ Row runs and holds a place"] --> R2{"⏳ Newest line says KVB-WAITS?"}
    R2 -- "🟢 yes" --> R3["🅿️ Its place is free, the next row starts"]
    R3 --> R4{"📝 Another line?"}
    R4 -- "🔴 no" --> R3
    R4 -- "🟢 yes" --> R1
    R2 -- "🔴 no" --> R1
```

## Acceptance Criteria

- [x] With one place, the next queued row runs to its end while the first one says that it waits.
- [x] A row that waits longer than the limit of 277 still runs and is not handed to the CLI.
- [x] A waiting line that names an address asks nothing of the operator, one that asks for a password or a yes does.
- [x] After its next line the row holds its place again.
- [x] With 32 waiting rows beside its places the runner takes no other one.
- [x] The page on operator rows names the sign.

### Tests

- Unit:
  - [x] what is a waiting line and what is a question: `tests/test_needs_you_prompts.py`; the most rows at once: `tests/test_hub_rows_queue.py`.
- Integration:
  - [x] the first four criteria with real rows in one runner: `tests/test_needs_you_runner.py`.
- E2E: n/a: no page changes.
