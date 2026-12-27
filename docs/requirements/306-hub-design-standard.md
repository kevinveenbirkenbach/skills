# 306 - Hub Design Standard: Symbols, One Line, No Overflow

## User Story

As the operator, I want every hub view to show symbols instead of words,
names on one line and nothing bursting its frame, so that each view reads
at a glance and stays calm without me asking for it again per page.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Symbols over words**: a control shows a symbol or emoji; its meaning
   sits in the tooltip (`data-tip` and `aria-label`), never in a visible
   label inside list rows, cards and toolbars.
2. **Names on one line**: agent, task and file names never wrap; they end
   in an ellipsis and the tooltip carries the full name.
3. **Nothing bursts its frame**: no element is wider or taller than its
   box; no horizontal scrolling of a view. Phone exception (operator pick
   2026-12-09, card `0fdc49404da18824`): at 640 px and below a toolbar may
   be the one sideways-scrolling icon row of 219 decision 4, which is how
   089's task toolbar stays one row at 390 px; the view around it still
   never scrolls sideways. Rejected: no sideways scroll at all, the toolbar
   wrapping to two rows at 390 px (would amend 219 decision 4).
4. **Defaults over configuration**: a control in its default state is
   hidden or faint until hover or focus; an explanation paragraph moves
   into an ⓘ tooltip on its title.
5. **Binding through a check**: a requirement plus an automatic check that
   every hub lane must pass. Rejected: requirement only (review misses
   it), fixing only the Agent priority page.
6. **Width**: the check runs at 900 px and at the default desktop width.
7. **Files**: `tests/e2e/` (new check over every leaf view), the lane
   briefs, `docs/requirements/README.md`.
8. **Resources shows, Controls steers** (313; confirmed by the operator,
   operator pick 2026-12-09: confirm, Accounts stays): Resources
   (`#resources`) holds no control that saves a setting; such a control
   lives under Controls. Controls that only change what the view shows are
   not steering, even when the hub keeps the choice: a panel or line pick,
   a filter, a time window. They carry `data-view-choice`, which the check
   honours. Account records count as data entry, not as settings, and stay
   on Resources; the new leaf Controls › Strip stays (operator pick
   2026-12-09).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔍 A · Automatic check"]
        A1["🧩 E2E walk over every leaf view"] --> A2["📏 Wrap, overflow, word-label rules"]
        A2 --> A3{"🧪 Negative controls caught?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🧹 B · Existing views"]
        B1["📋 List today's violations"] --> B2["🛠️ Fix per view"]
        B2 --> B3{"🧪 Check green on all views?"}
        B3 -- "🔴 no: fix" --> B2
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B2
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Check

- [x] One e2e test opens every leaf view of the navigation tree (292) at
      900 px and at 1440 px.
- [x] It fails when a name element (agent, task, file) spans more than one
      line box.
- [x] It fails when an element's right edge exceeds its card's or the
      viewport's right edge, or a view scrolls horizontally.
- [x] It fails when a button inside a list row, card or toolbar shows a
      visible text label longer than one character without an icon.
- [x] It fails when a control lacks both `data-tip` and `aria-label`.
- [x] It fails when a Resources view, with every panel shown and the
      metric card open, shows an `input`, `select`, `textarea` or Save
      button outside a `data-view-choice` group (decision 8).
- [x] An allow-list in the test names each deliberate exception with its
      reason, like `ALLOWED` in `tests/test_page_motion.py`.

### Views

- [x] Every leaf view passes the check, or has an allow-list entry.

### Tests

- **Unit**: n/a: the rules need layout, which only a browser computes.
- **Integration**: n/a: no server-side behaviour changes.
- **E2E**: the check above, plus one negative control per rule (a
  wrapped name, an overflowing row, a worded button, a control without a
  tooltip, an input under `#resources`) injected into a fixture view must
  each fail it; the same input under another tab must not.
