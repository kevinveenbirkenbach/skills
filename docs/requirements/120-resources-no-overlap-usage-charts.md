# 120 - Resources without Overlaps and Usage Charts

## User Story

As the operator, I want the Resources panels never to overlap and the
usage shown as switchable charts above its table, so that I read the page
without broken layout and see at a glance where the tokens go.

## Decisions (operator-confirmed 2026-11-28; do not re-litigate)

1. **No overlap**: no Resources panel shrinks below its content; in fit
   mode the page scrolls instead, and a panel never paints over another.
   This fixes Usage drawn over Accounts and the Context per turn table
   leaving its card. Rejected: a scrollbar inside each panel.
2. **Chart above the table**: the Usage tab gets a chart above its table,
   switchable `Table only | Bars | Pie | Timeline`, plus `Tokens | $`;
   both choices are kept in the hub settings. Rejected: a switch that
   replaces the table.
   - Bars: the top 10 of the current grouping (skill, agent, model and the
     rest of the group choices), stacked input, output and cache, plus a
     `rest` bar.
   - Pie: the share per group of the current grouping, the top 10 plus a
     `rest` slice, labelled with the share.
   - Timeline: a stacked area per top-10 group over the period, reusing
     the Resources chart code and its series chips.
3. **Drill by click**: a click on a bar, slice or band drills in as a
   table row does today.
4. **Context per turn folds**, closed by default.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📐 A · Layout"]
        A1["🧱 Panels keep their height, the page scrolls"] --> A2{"🧪 Unit and E2E green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["📊 B · Usage charts"]
        B1["📊 Bars, pie and timeline above the table"] --> B2["💲 Tokens and dollars, drill by click"]
        B2 --> B3{"🧪 Unit and E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Layout

- [ ] At 1366 x 768 and at 390 px wide, with every panel picked, no
      panel's box overlaps another and every table stays inside its card.

### Charts

- [x] Bars, Pie and Timeline render for the skill and the agent
      grouping, each with at most 10 groups plus `rest`.
- [x] The `$` switch changes the values to estimated dollars.
- [x] A click on a bar, slice or band drills in like the matching table
      row.
- [x] A reload keeps the chart type and the unit.
- [x] Context per turn is folded on first load.

### Tests

- Unit:
  - [x] Top-10 plus rest, pie shares and the timeline series (node).
- Integration:
  - [x] `/api/usage` carries the estimated dollars per part of each row
        and a timeline per hour or day of every group key.
- E2E:
  - [ ] A Resources spec checks the panel boxes for overlap at both sizes
        and switches through the chart types and units.
