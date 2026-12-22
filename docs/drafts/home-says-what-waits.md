# Home Says What Waits

## User Story

The operator looks at the hub on the phone to learn whether an agent needs
them, and a Home without pins answers "Nothing pinned yet" while cards wait.
While something waits, Home shows its "waits on you" tile on its own,
pinned or not. One look tells the operator whether to act or to put the
phone away.

As the operator, I want Home to show what waits for me also when I pinned
nothing, so that one look at any screen size tells me whether to act.

Measured on commit `895030c` at 390×844 with the test data and no pins: the
signal is the count on the Tasks tab, a small pill in the third row of the
head, and the alarm banner; the dock shows the filter and the Live dot.
Each of these is decided: the empty card by 037, the count on the tab by
357, the Live dot by 219. This draft asks to amend 037 for the case that
something waits.

## Decisions (proposed; the operator confirms or changes them)

1. **The tile of 333 shows on its own:** while a card or an operator row
   waits, Home shows the "waits on you" tile that 333 gave it, first on the
   page, whether it is pinned or not. A pinned tile stays where the operator
   put it and is not shown twice.
   - Rejected: a count in the phone dock (219 lets the strip shrink to the
     Live dot); a push message (a new feature); a new line of its own (the
     tile exists).
2. **Nothing waits:** an unpinned Home shows "Nothing pinned yet" as today.
3. **Counts as today:** the tile counts what it counts today; the count on
   the Tasks tab stays the count of cards (357).
4. **The alarm stays where it is:** a mayday keeps its banner (137); the
   tile does not repeat it.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Operator reads the draft"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🏠 A · The tile"]
        A1["📌 Tile of 333 without a pin while something waits"] --> A2["🧹 No second copy when it is pinned"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1{"💬 Operator feedback with screenshots?"}
    B1 -- "✏️ changes" --> A1
    B1 -- "👍 fits" --> C1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

- [ ] At 390×844 with two cards waiting and no pins, the tile is the first
      thing below the head and the banner, and a tap on its first item opens
      that item.
- [ ] With nothing waiting and no pins, Home shows "Nothing pinned yet" and
      no tile.
- [ ] When the last waiting card is answered, the tile leaves without a
      reload.
- [ ] A pinned tile keeps its place and its size; Home shows it once.
- [ ] The tile lies on a plate and its text reaches 4.5:1 in both themes.

### Tests

- Unit:
  - [ ] Home draws the tile for an unpinned Home with waiting items and
        leaves it out without them.
- E2E:
  - [ ] The criteria above at 390×844 and 1366×768, measured in Chromium.
