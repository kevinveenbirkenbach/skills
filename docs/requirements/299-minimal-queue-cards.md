# 299 - Minimal Queue Cards

## User Story

As the operator, I want each queue card to show only who, what, its state
and one bar, with details one click away, and a Start now button that
always does something visible, so that I read the queue at a glance and
trust its controls.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Minimal: who, what, state, one bar**: a mini card shows the avatar,
   a short title, a status dot, one progress/ETA bar, a one-line reason
   and Start now as an icon. Sliders, learned values and times appear
   only in the detail view.
   - Rejected: a compact card with 3 thin bars; list rows.
2. **Pinned queue widget**: on Home it shows only the cards strip; no
   agent feedback, headings or settings.
3. **Start now** (bug, being fixed): the green main part did nothing.
   The main part starts flexible, the arrow absolute (requirement 285);
   every no-op shows a toast naming why; the widget repaints after each
   click.
4. **Relation**: slims the cards of requirements 215, 240 and 248; their
   motion is requirement 300.
5. **Files**: `orchestrator/templates/queuetab.js`, `page-queue.js`,
   `page-home.js`, `cmdchip.js`, `style-ui.css`.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from the 2026-12-07 picks"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🃏 A · Mini card"]
        A1["🧑 Avatar, short title, status dot"] --> A2["📊 One progress/ETA bar, one-line reason"]
        A2 --> A3["▶️ Start now icon: main flexible, arrow absolute, toast on no-op"]
        A3 --> A4["🔍 Sliders, learned values, times move to the detail view"]
        A4 --> A5{"🧪 Unit + E2E green?"}
        A5 -- "🔴 no: fix" --> A1
    end
    A5 -- "🟢 yes" --> B1
    subgraph B["📌 B · Pinned widget"]
        B1["🧹 Cards strip only"] --> B2{"🧪 E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback (queue tab and Home screenshots)?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### Mini card

- [x] A mini card contains exactly: avatar, short title, status dot, one
      bar, one reason line, Start now icon.
- [x] The reason is one line, cut with an ellipsis; the full reason is in
      its tooltip.
- [x] No slider, learned value or time stamp renders on a mini card;
      clicking the card opens the detail view that shows them.

### Start now

- [x] Clicking the main part of Start now on a waiting job starts it
      flexible: `queue.py list --json` shows `priority.mode == flexible`
      for it.
- [x] The arrow starts it absolute.
- [x] A click that changes nothing (job already running, job gone) shows
      a toast naming the reason.
- [x] After any click the widget repaints within one poll cycle.

### Pinned widget

- [x] The Home queue widget contains only the cards strip: no headings,
      no agent feedback, no settings controls.

### Tests

- Unit:
  - [x] the mini card renderer emits only the six parts for a waiting,
        running and finished job;
  - [x] negative control: a job with learned values still shows none on
        the mini card.
- Integration:
  - [x] fake queue: Start now main and arrow reach `queue.py override`
        with `--mode flexible` and `--mode absolute`; a no-op returns a
        reason the toast shows.
- E2E:
  - [x] Chromium (`tests/e2e/test_queue_cards_e2e.py`,
        `tests/e2e/test_queue_override_e2e.py`): assert card parts, click
        Start now main and arrow, check toast on a no-op, check the Home
        widget holds only the strip.
