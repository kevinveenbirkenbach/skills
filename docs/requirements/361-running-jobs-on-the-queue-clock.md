# 361 - Running Jobs on the Queue Clock

## User Story

As the operator, I want the queue clock to show the running jobs on the same
dial as the waiting ones, ending at 12 o'clock where waiting begins, and to
switch either group on and off, so that I see the whole queue at once.

## Decisions (operator-confirmed 2026-12-14; do not re-litigate)

1. **One ring, running before 12** (card 545198a3, the operator's answer):
   running and waiting jobs share one ring; 12 o'clock marks where waiting
   begins and running ends. The waiting jobs run clockwise from 12 in queue
   order; the running jobs sit counter-clockwise before 12. Rejected: an
   inner ring, a split dial.
2. **Order of the running jobs** (proposal, operator may revise): the
   running job closest to its end (the highest share of its kind's p85 run
   time, 316) sits nearest 12.
3. **Glow and arc**: running jobs carry a green glow and their progress arc
   (316).
4. **Switches**: two chips in the toolbar, Running and Waiting, each with its
   status icon (the design rules refuse glyph text in buttons), show or hide
   each group in clock mode; the browser remembers them; the filter's status
   of 362 drives the same set.
5. **No "null" in the centre**: a running job without a headline shows its
   title; without a running job the line stays empty.
6. **Files**: `queueclock.js`, `queue/modes.js` and their stylesheet.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛠️ A · Implementation"]
        A1["🕛 Running before 12, switches, centre title"] --> A2{"🧪 Unit, E2E green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Dial

- [ ] With 3 running and 15 waiting jobs the dial shows 18 avatars: the 15
      waiting ones clockwise from 12 in queue order, the 3 running ones
      counter-clockwise before 12.
- [ ] The running job with the highest share of its p85 run time sits
      nearest 12.
- [ ] The centre's first line never reads "null", also for a running job
      whose headline is null.

### Switches

- [ ] The Running and Waiting chips hide and show their group; after a
      reload the switches are as left.
- [ ] The chips show in clock mode only; the row view hides them.

### Tests

- Unit:
  - [ ] Slot angles of running and waiting jobs for 0, 1 and 3 running and
        0, 1 and 15 waiting; the running order; the centre title for a
        null headline.
- Integration:
  - [ ] n/a: page-only change on the queue state the hub already sends.
- E2E:
  - [ ] A fixture with 3 running and 15 waiting jobs: positions around 12,
        both switches and the reload.
