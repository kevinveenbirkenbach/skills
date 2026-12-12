# 184 - Filter Bar: Inline Icons and Hub History

Superseded by [298](298-one-filter-in-the-bottom-bar.md): nothing is built; the funnel stays the one filter (operator pick 2026-12-09).

## User Story

As the operator, I want the task filter's chips, history, save and open
actions as icons inside the filter field, so that the bar stays calm and my
filters follow me to every browser.

## Decisions (operator-confirmed 2026-12-03; do not re-litigate)

1. **Inline icons + omnibox**: trailing icons inside the field: ▾ with the
   count of active chips (opens the chip row as a dropdown), 🕘 history, 💾
   save, 📂 open, 🎤 mic. Focusing the empty field lists recent queries and
   bookmarks like a browser address bar. Rejected: icons without omnibox
   suggestions, and one ▾ menu with tabs (one click more).
2. **No fixed chip row**: the chips below the bar move into the ▾ dropdown.
3. **Save and open, not bookmark**: 💾 (`bi-floppy`) names and saves the
   current filter, 📂 (`bi-folder2-open`) lists the saved ones to load or
   delete. Both live in the hub settings (`settings.bookmarks`, as today).
4. **History in the hub**: the last 20 distinct queries per view are kept in
   the hub settings for every browser. Rejected: per browser.
5. **Reuse**: the field's 🕘 of `micFrame` (`page-mic.js`) is reused; the
   Tasks search drops its `data-no-history` opt-out.
6. **[Symbols over text](../design-rules.md#symbols-over-text)**: every icon explains itself in its tooltip.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧩 A · Field"]
        A1["▾ 🕘 💾 📂 icons in micFrame"] --> A2["📋 chip dropdown, omnibox list"]
        A2 --> A3{"🧪 Unit tests green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["💾 B · Hub storage"]
        B1["🗄️ settings.history per view, cap 20"] --> B2{"🧪 Integration green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

### Field

- [ ] ~~The Tasks bar shows no chip row below the field; ▾ in the field carries the chip count and opens the chips.~~ superseded by 298 (operator pick 2026-12-09)
- [ ] ~~🕘, 💾 and 📂 sit inside the field; each has a tooltip and an aria-label.~~ superseded by 298 (operator pick 2026-12-09)
- [ ] ~~Focusing the empty field lists up to 10 recent queries and the saved filters; Enter or a click loads one.~~ superseded by 298 (operator pick 2026-12-09)

### Storage

- [ ] ~~A query run in one browser appears in 🕘 of another browser after its next snapshot.~~ superseded by 298 (operator pick 2026-12-09)
- [ ] ~~`settings.history` keeps at most 20 distinct queries per view, newest first.~~ superseded by 298 (operator pick 2026-12-09)
- [ ] ~~💾 saves under a name into `settings.bookmarks`; 📂 deletes one with its ✕.~~ superseded by 298 (operator pick 2026-12-09)

### Tests

- [ ] ~~Unit: history dedup and cap, omnibox list order, chip count.~~ superseded by 298 (operator pick 2026-12-09)
- [ ] ~~Integration: `/api/settings` round trip of `history` and `bookmarks`.~~ superseded by 298 (operator pick 2026-12-09)
- [ ] ~~E2E: save a filter, reload, open it from 📂; the chip row stays hidden until ▾.~~ superseded by 298 (operator pick 2026-12-09)
