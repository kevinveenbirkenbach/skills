# 114 - Queue Tab: Now, Settings, Learned

## User Story

As the operator, I want the Queue tab to show what runs and waits first and
the settings and learnings only when I ask, so that I see my options at a
glance instead of every table at once.

## Decisions (operator-confirmed 2026-11-28; do not re-litigate)

1. **Three sub-tabs**: the Queue tab of Controls splits into Now,
   Settings and Learned; Now comes first and is the default. Rejected: one
   page with folds; a timeline lane. The Rules and Schedules tabs stay as
   they are.
2. **Now**: running and waiting jobs as cards in grant order, each with
   id, kind, agent, task, ETA and the reason it waits in plain words, and
   the actions Start now (073) and Cancel for own jobs; the empty state
   reads `Nothing waits`.
3. **Settings**: the fields grouped as Load band, Slots and Disk, each
   with a one-line meaning; rarely used fields folded under Advanced; the
   staged Apply bar with one passkey stays.
4. **Learned**: Kinds, Signatures and Last runs, each folded by default
   behind a one-line summary.
5. **Kept per browser**: the open sub-tab stays across reloads.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🚦 A · Queue tab"]
        A1["🗂️ Sub-tabs Now, Settings, Learned"] --> A2["🃏 Job cards on Now"]
        A2 --> A3["⚙️ Grouped settings and folded learnings"]
        A3 --> A4{"🧪 Unit and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Now

- [x] Now is the default sub-tab and shows no table.
- [x] Every running and waiting job shows as a card in grant order; every
      waiting card names its reason.
- [x] Start now and Cancel act on the job; with no job the tab reads
      `Nothing waits` (`tests/e2e/test_queue_tab_subtabs_e2e.py`,
      `tests/test_hub_queue_controls.py`).

### Settings and Learned

- [ ] ~~Settings shows the groups Load band, Slots and Disk with their
      meanings and Advanced folded; Apply still signs once.~~ superseded by
      270 (operator pick 2026-12-09)
- [ ] ~~Learned shows Kinds, Signatures and Last runs folded, each with its
      summary line.~~ superseded by 270 (operator pick 2026-12-09)

### Kept

- [x] A reload keeps the open sub-tab.

### Tests

- Unit:
  - [x] The grouping of settings and the plain-word reasons (node).
- Integration:
  - n/a: the queue endpoints stay as they are.
- E2E:
  - [x] A Controls spec walks the three sub-tabs, starts a waiting job
        and reloads.
