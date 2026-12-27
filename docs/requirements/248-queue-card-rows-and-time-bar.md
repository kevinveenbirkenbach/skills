# 248 - Queue Cards: Fixed Rows, Times and a Time Bar

## User Story

As the operator, I want every queue card to show the same rows at the same
height, when it was queued, since when it runs, a time bar and the progress
of a running job, so that I read across the cards from left to right and
see at once what waits, what runs and how long it will take.

## Decisions (operator-confirmed 2026-12-06; do not re-litigate)

1. **Origin**: operator screenshots 2026-12-06 ~19:20; optional parts of
   the card (command line, Job, a reason over several lines, Start now on
   waiting cards only) shift every row below them.
2. **11 fixed rows** (card b0980d0968cfa8a4), in this order on every card:
   head (badge, face, title, state) · command (or `–`) · CPU · RAM · Disk ·
   Queued at · Running since (or `–`) · ETA (or `–`) · time bar · reason
   (at most two lines, the full text as tooltip) · action slot. Job, Kind,
   Agent and Task move into the card's sheet. Rows line up across cards to
   the pixel. Rejected: 15 rows keeping Kind, Agent and Task on the card;
   a compact 8-row card.
3. **ETA steps down, median, marked ≈** (card 8598fffeb5a8f7f9): the job's
   own command median from 5 runs; else its own median from 1 to 4 runs;
   else the median of its kind; else the median over all finished jobs.
   Every fallback shows `≈` and names its source in the tooltip. Rejected:
   the mean over all jobs (mixes 30-second lints with 40-minute gates), the
   mean of the kind only.
4. **Own scale per card, overrun red** (card a948809feed3e451): 0 % is
   the time queued, 100 % the expected end. A waiting card shows two
   colours (waited, expected wait until start), a running card three
   (waited, ran, remaining). Past the ETA the bar grows a red part. No ETA
   at all: the bar shows the waited part only. Rejected: one shared time
   axis for all cards, amber overrun.
5. **The ring in the action slot** (card ae71d4c8f096e6da): where a waiting
   card shows Start now, a running card shows a filled ring with its
   percent in the middle (ran ÷ (ran + remaining)); past the ETA it reads
   100 % with a red edge; without an ETA it turns as an indeterminate ring.
   Rejected: the ring in the head instead of the state pill, the ring
   around the avatar.
6. **Times from the queue**: `queue.py list --json` passes each job's
   `enqueued` and `granted` timestamps, its expected start and the ETA's
   source on to the hub; the hub shows local clock times.
7. **Out of scope**: Start now's pressed state and the placement
   explanation (requirement 249), the widget (requirement 250).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Analysis + five decision cards"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["⏱️ A · Queue data"]
        A1["📤 list exports enqueued, granted, start ETA, ETA source"] --> A2["📉 ETA step-down: own 5+, own 1-4, kind, all"]
        A2 --> A3{"🧪 Unit green, negative controls red?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🃏 B · Card"]
        B1["📏 11 fixed rows on a shared grid"] --> B2["🌈 Time bar: 2 or 3 colours, red overrun"]
        B2 --> B3["⭕ Ring in the action slot"]
        B3 --> B4{"🧪 E2E green?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Queue data

- [x] `queue.py list --json` holds `enqueued`, `granted` (null while
      waiting), `start_eta_s` and `eta_source` (`own`, `own-few`, `kind`,
      `all`) for every job.
- [x] With 3 runs of its own command the ETA uses their median and reads
      `own-few`; with none of its own but 5 of its kind it reads `kind`;
      with no history of its kind it reads `all`.

### Rows

- [ ] ~~Every card has the 11 rows in the decided order; in Chromium at 1366
      px each row's top edge is equal (±1 px) on every card of the row,
      running and waiting alike.~~ superseded by 299 (operator pick
      2026-12-09)
- [x] An empty value reads `–`; a reason longer than two lines is cut and
      its full text is the tooltip.
- [x] Job, Kind, Agent and Task appear in the card's sheet.

### Time bar and ring

- [x] A waiting card's bar has two parts, a running card's three; a job
      past its ETA shows a red part.
- [x] A running card's action slot holds a ring whose percent equals ran ÷
      (ran + remaining), rounded; without an ETA it is indeterminate.
- [x] ETAs from a fallback show `≈` and their source in the tooltip.

### Tests

- Unit:
  - [x] ETA step-down per source; negative control: without the step-down
        a command with 3 runs has no ETA.
  - [x] bar parts and ring percent from fixed timestamps, including the
        overrun.
- Integration:
  - [x] the hub's queue state carries `enqueued`, `granted`,
        `start_eta_s` and `eta_source` from a stubbed `queue.py list`.
- E2E:
  - [x] Chromium at 1366 and 390 px: two waiting and two running cards
        (one past its ETA, one without ETA); row tops equal, bar parts,
        ring; screenshots.
