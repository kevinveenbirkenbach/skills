# 137 - One Closable Notice

## User Story

As the operator, I want every notice (toasts, waiting-time and undo timers,
speech bubbles) to look the same and carry a visible X, so that I can close
any of them at once instead of waiting.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **One component**: a single `notice()` in `page-dom.js` draws title,
   lines, an X button (`bi-x-lg`, "Close"), tone and an optional timer;
   toasts, undo and timer toasts and docked speech bubbles all use it, with
   one CSS block.
2. **Merge duplicates**: a notice with the same title and lines as a
   visible one bumps a `×N` counter instead of stacking.
3. **Errors stay until closed**: error notices have no timeout; info
   notices still fade after 9 s.
4. **Close all**: with 2 or more notices visible, a "Close all" X above the
   stack closes every one.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔔 A · Notice"]
        A1["🧩 notice() with X, tone, timer, ×N"] --> A2["🔁 Toasts, timers and bubbles moved onto it"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Notice

- [ ] Every toast shows an X; clicking it closes only that notice; Esc
      closes the newest.
- [ ] Two identical "Release: 10 decisions: not signed" errors show one
      notice with `×2`.
- [ ] An error notice is still visible after 60 s; an info notice is gone
      after 9 s.
- [ ] With 2 or more notices, "Close all" closes every one.

### One spot

- [ ] Undo and timer toasts and docked speech bubbles render through
      `notice()`; no other close control remains for them.
- [ ] One CSS block styles every notice; the old per-kind close styles are
      gone.

### Tests

- Unit:
  - [ ] Duplicate merge, timeout by tone, close all, Esc.
- Integration:
  - n/a: page-only change, no server change.
- E2E:
  - [ ] X, `×2` and close all on toasts, timers and bubbles, with the same
        look at 1920, 1366 and 390; screenshots for the operator's check.
