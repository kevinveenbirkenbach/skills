# 240 - Queue cards: order, output and needs

## User Story

As the operator, I want to reorder the queue by dragging its cards, read a
running job's output with one click and see at a glance what each job needs
against what is free, so that I steer the machine without reading logs or
guessing why a job waits.

## Decisions (operator-confirmed 2026-12-05; do not re-litigate)

1. **One-line title beside the avatar**: the card title is one line next
   to the avatar, cut with an ellipsis, the full title as its tooltip.
   Rejected: wrapping titles (cards of different heights).
2. **Drag within its band, signed** (card 0c7c4e50caa2df57): a drop is one
   passkey signature of `queue.py move <id> --before <id>`; hotfix jobs stay
   above every other band, the operator orders freely inside a band; the pin
   ends when the job starts. Rejected: dragging above a hotfix, arrows
   instead of drag.
3. **Sheet with live masked tail** (card 9555be5ed6d48a11): a click or Enter
   on a card opens a sheet with the last 200 lines of the job's log,
   refreshed every 2 seconds, passed through the hub's credential masker,
   following the end until the operator scrolls up; a finished job shows its
   last lines and exit code. Rejected: the full log streamed (heavy, more
   for the masker to miss), 20 lines inside the card (the grid jumps).
4. **Three bars per card and a head strip** (card 1b05d4772830c8a8): each
   card shows CPU, RAM and disk as need, free and delta; the delta is red
   when too little is free, orange within 5 % of the need, green with
   headroom. The need is the job's learned footprint, else the queue's
   `required` default for an unlearned kind. A strip above the grid shows
   the same for the next job in line and the reason it waits. Rejected: one
   dot per card, a table above the grid.
5. **Cancel a waiting job, reason required, by call** (card
   6e4a2009f18558d5): the sheet of a waiting job shows `Cancel…` beside
   `Start now`; a reason line is required, and one passkey signature runs
   `queue.py cancel <id> --operator --reason <text>`, which removes the job
   and sends the job's agent a radio call: "Operator cancelled queue job
   <id> (<command>): <reason>". A running job has no Cancel and is never
   cut short. Rejected: cancelling running jobs too (a gate or deploy cut
   midway leaves half-written state), an optional reason by post (the agent
   waiting on `queue.py hold` stays blocked until it notices).
6. **One row in queue order, snap scroll** (card 42f6f8cf920d5772): every
   card stands in one row, never a second one; running jobs first, then the
   waiting ones by queue position. Wheel and trackpad scroll sideways, cards
   snap to their left edge, a thin scrollbar runs below, and fading edges
   with `‹ ›` buttons show when more lies beyond. Rejected: newest first
   (the next job to start sits at the far end), rows until cut off (two
   layouts to learn).
7. **Position badge** (card e1530fcb5e885dca): a round badge left of the
   avatar reads `#n` for a waiting job and `▶` for a running one, its
   tooltip "Position n of m in the queue"; the job sheet shows the same.
   Rejected: a large watermark number, `3/12` inside the status pill.
8. **Carousel, off by default** (card eb77c37e890a0df9): the widget's `⋯`
   menu offers "Carousel: Off / Slow / Normal", saved per browser; switched
   on, the row glides right to left one card at a time and loops, pauses
   while the pointer is over it, a card has focus or a sheet is open, and
   never moves under reduced motion. Rejected: no carousel at all, a
   carousel on by default.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧮 A · Queue"]
        A1["🔀 queue.py move, needs per job in list --json, log tail route"] --> A2{"🧪 Unit and integration green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🖥️ B · Hub cards"]
        B1["🏷️ One-line title, drag and drop, output sheet, need bars, head strip"] --> B2{"🧪 E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback with screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### Queue

- [x] `queue.py move <id> --before <id>` reorders two waiting jobs of the
      same band and refuses a move across bands or above a hotfix job.
- [x] A moved job's pin is gone once it starts (`queue.py list --json`).
- [x] `queue.py list --json` gives each waiting job `needs` (CPU %, RAM
      bytes, disk bytes) and the host's `free` values the queue used.
- [x] The hub's log route returns at most the last 200 lines of one job's
      log, masked, and refuses a path outside the queue's log directory.
- [x] `queue.py cancel <id> --operator --reason <text>` removes a waiting
      job of any session, sends its agent the radio call with the reason,
      and refuses a running job or an empty reason.
- [x] `signing.queue_argv` accepts that cancel form and refuses it without
      `--reason`.

### Hub

- [x] Every queue card title is one line beside the avatar, with the full
      title as `title` attribute.
- [x] A drop signs once with the passkey and the new order shows after the
      next refresh; a cancelled passkey leaves the order unchanged.
- [x] A click on a running card opens the sheet with the masked tail; it
      refreshes while open and stops when closed.
- [ ] ~~Each card shows three bars with need, free and a red, orange or green
      delta; the strip above the grid names the next job and its reason.~~
      superseded by 299 (operator pick 2026-12-09)
- [x] The sheet of a waiting job shows `Cancel…`, a running job's sheet
      does not; Cancel stays disabled until a reason is typed.
- [x] The cards stand in one row at every widget height, running first,
      then waiting by position; `‹ ›` and the scrollbar reach the last card.
- [x] Each badge matches the job's position in `queue.py list --json`;
      running jobs show `▶`.
- [x] The carousel moves only when switched on, stands still on hover,
      focus, an open sheet and under reduced motion, and its setting
      survives a reload.

### Tests

- Unit:
  - [x] `tests/test_queue.py`: move within a band, refusal across bands,
        pin dropped at start, `needs` and `free` in `list --json`,
        operator cancel of a waiting job with its call, refusal of a
        running job and of an empty reason (negative control).
  - [x] `tests/test_hub_queue_cards.py`: delta colour boundaries (short,
        within 5 %, headroom), one-line title, row order and badges, the
        carousel's pause conditions.
- Integration:
  - [x] `tests/test_hub_queue_log.py`: tail route masks a planted secret,
        caps at 200 lines, refuses a traversal.
- E2E:
  - [x] `tests/e2e/test_queue_cards_e2e.py`: drag a card, sign, order
        changes; open the output sheet of a running job; bars render;
        cancel a waiting job with a reason, sign, the card is gone; at
        1920 and 390 one row with badges, `›` reaches the last card.
