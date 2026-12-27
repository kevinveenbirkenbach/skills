# 389 - Bottom Bar in Three Zones

## User Story

As the operator, I want the bottom bar to be calm and readable, with the
page's tools and filters clearly configurable, what waits on me in one
place and the system figures out of the way, so that I find every control
at once and the bar never feels crowded.

## Decisions (operator-confirmed 2026-12-16; do not re-litigate)

1. **Three zones** (pick 9e6738fe): left, the page's tools and the filter;
   middle, what waits on the operator; right, one compact System chip
   (live dot plus the pinned metrics) that opens a System sheet with date,
   sky, rates and every metric. One overflow rule replaces today's two
   separate "+N" menus. Rejected: two rows on wide screens; moving status
   to the top bar.
2. **Labelled filter with active chips** (pick 926b5140): a button "Filter"
   with its count; each active filter shows as a removable chip beside it,
   up to three, then "+N". The button opens the editor grouped by section,
   with a search field and "Clear all". Rejected: the button alone; a
   token search field.
3. **Metrics pinned in the sheet** (pick a7537b5c): the System sheet has a
   pin per metric; pinned metrics show in the chip, CPU and RAM by default,
   stored per browser. Rejected: fixed CPU and RAM; no metric in the bar.
4. **One "waits on you" item** (pick 1ba176c4): the middle zone shows the
   to-do total of requirement 388 with the p50 answer time; a click opens
   388's open-work sheet. The separate needs-you hand badge goes. Rejected:
   keeping the hand; no counts in the bar.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧱 A · Zones and overflow"]
        A1["📐 three zones, one overflow rule"] --> A2{"🧪 E2E layout at 1366, 1920 and 640 px green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🎛️ B · Filter, System chip, waits on you"]
        B1["🏷️ filter chips, 📌 metric pins, 🃏 middle item"] --> B2{"🧪 Unit + E2E green, negative control red?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit card, install from local"]
```

## Acceptance Criteria

### Zones

- [ ] The bar has exactly three zone containers in the order tools,
      waits-on-you, system (E2E DOM).
- [ ] At 1366x768 and 1920x1080 no zone overlaps another and the bar has no
      horizontal scroll (E2E bounding boxes).
- [ ] Items that do not fit fold into one overflow menu; no second "+N"
      exists (E2E at 1366 px with many page tools).
- [ ] Below 640 px the system zone collapses to its live dot and the sheet
      still opens (E2E).

### Filter

- [ ] The filter button reads "Filter" and its count of active filters
      (E2E).
- [ ] Each active filter shows as a chip with a remove control, at most
      three, then "+N"; removing a chip drops that filter (E2E).
- [ ] The editor groups filters by section, has a search field and
      "Clear all" (E2E).

### System chip and sheet

- [ ] The chip shows the live state and the pinned metrics; CPU and RAM by
      default (E2E).
- [ ] Pinning or unpinning a metric in the sheet changes the chip at once
      and survives a reload in the same browser (E2E).
- [ ] The sheet shows date, sky note, rates and every metric (E2E).

### Waits on you

- [ ] The middle zone shows 388's to-do total and the p50 answer time; a
      click opens the open-work sheet (E2E).
- [ ] `#needs-you-badge` no longer exists (E2E DOM).

### Tests

- Unit: the metric pin store and the single overflow rule through the node
  probe; a negative control proving them red on the base code.
- Integration: n/a: no server change beyond 388's counts.
- E2E: one Chromium spec for zones, filter, system and the middle item, at
  1366, 1920 and 640 px, with screenshots for the operator's feedback
  checkpoint.
