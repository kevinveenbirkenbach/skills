# 127 - Board Columns and Lanes for Tasks, PRs and Issues

## User Story

As the operator, I want the Tasks board to show agent tasks, pull requests
and issues in one status flow, with the columns and lanes I pick, so that
I see what is open across repositories or within one at a glance.

## Decisions (operator-confirmed 2026-11-29; do not re-litigate)

1. **One column set**: `Open · Draft · Review · Changes requested ·
   Waiting · Running · Ready to merge · Done`. Each item type maps into it:
   agent tasks to Waiting, Running and Done; PRs to Draft, Review, Changes
   requested, Waiting (checks running), Ready to merge and Done (merged or
   closed); issues to Open, Running (a linked PR is open) and Done. One
   mapping function per type. Rejected: a board per type; a fixed union
   without picker. **Replaced by [480](480-the-board-steers-all-work.md) in one point:**
   Waits on you, Laptop, Remote and Done always stand, any other column
   while a shown card is in it.
2. **Column picker**: a `Columns` menu on the board head ticks the shown
   columns; presets `Agents`, `PRs`, `Issues` and `All` set them in one
   click; kept in the hub settings. **Replaced by [480](480-the-board-steers-all-work.md):**
   the cards decide which columns stand, nobody picks them.
3. **Hidden columns**: a card whose column is hidden is not drawn; the
   hidden eye of [221](221-hidden-eye.md) in the header counts them, and a
   click on the count shows them (221 replaced the former `N in hidden
   columns` text). Rejected: folding cards into a neighbour column.
   **Replaced by [480](480-the-board-steers-all-work.md):** no column hides a card, an empty one folds to a
   strip.
4. **Switchable lanes**: `Lanes: Priority | Repository | Account | Type |
   None`, Priority as today by default, kept in the hub settings; the repo
   and account filters still narrow the board.
5. **Other views**: GitHub items (124) also appear in the List (status,
   repo, author, age, checks; sortable), the Timeline (bar from opened to
   now or merged, coloured by column), the dependency graph (edges for
   `closes #n`, PR and issue links, agent task and PR on the same branch)
   and a new Repo × status matrix (repositories as rows, the columns above
   as columns, counts in cells; a click filters the board).
6. **Lanes become pages** (decision 6a49bc23, operator pick "Page the
   lanes" 2026-12-11): when the lanes outgrow the leaf (293), the board
   pages its lanes, as many per page as the height holds (two or three on
   a laptop), behind the leaf pager with one dot per page named by its
   lanes; the fit shrinks the lane page before any cell, so a cell keeps
   its full card count and pages its cards only when one lane alone
   outgrows the leaf. Every lane mode pages the same way; the queue line
   joins the cards of the shown page. Rejected: folding lanes, drawing
   lanes on demand, keeping every lane and cutting the cells.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🗂️ A · Board"]
        A1["🧭 Column set and type mapping"] --> A2["☑️ Column picker and presets"]
        A2 --> A3["🛤️ Switchable lanes"]
        A3 --> A4{"🧪 Unit and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["📈 B · Other views"]
        B1["📋 List and Timeline"] --> B2["🕸️ Dependency edges"]
        B2 --> B3["🟥 Repo by status matrix"]
        B3 --> B4{"🧪 Unit and E2E green?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Board

- [x] Fixture items land in their columns: a draft PR in Draft, a PR with
      requested changes in Changes requested, a merged PR in Done, an issue
      with an open linked PR in Running, an agent task as today.
- [x] ~~The preset `PRs` shows exactly Draft, Review, Changes requested,
      Waiting, Ready to merge and Done; a reload keeps the choice.~~
      replaced by [480](480-the-board-steers-all-work.md)
- [x] ~~With Draft hidden, the hidden eye (221) shows the count 1 for one
      draft PR and a click on the count shows it.~~
      replaced by [480](480-the-board-steers-all-work.md)
- [x] `Lanes: Repository` draws one lane per repository; `None` draws one
      lane.
- [ ] Decision 6 (6a49bc23): with more lanes than the leaf holds, the
      board shows the lanes of one page, a dot per page names its lanes,
      the cells keep their full card count, and no leaf scrolls at 1920,
      1366 and 390 px (test_leaf_pages_e2e, test_board_running_e2e,
      test_queue_overlay_e2e; unit scene `first` in test_hub_leaf_fit).

### Views

- [x] The List sorts GitHub items by age; the Timeline draws a bar per PR
      from its opening.
- [x] The graph draws an edge from a PR to the issue it closes.
- [x] The matrix cell for one repository and Review shows the fixture
      count and its click filters the board.

### Tests

- Unit:
  - [x] The mapping per type, ~~the picker presets, hidden counts~~
        replaced by [480](480-the-board-steers-all-work.md), and lane
        grouping (node).
- Integration:
  - n/a: the views read the items of 124 through the existing API.
- E2E:
  - [x] A Tasks spec with fixtures switches ~~presets,~~ lanes and views and
        checks columns, ~~the hidden count,~~ a graph edge and a matrix click;
        replaced by [480](480-the-board-steers-all-work.md)
