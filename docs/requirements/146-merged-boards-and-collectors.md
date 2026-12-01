# 146 - Merged Boards and Collector Cards

## User Story

As the operator, I want one board that merges agent tasks, GitHub,
OpenProject, Gantt plans and artifacts, with linked items grouped, so that
I see all work without duplicates and can still narrow to one board.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **Merged plus switcher**: the board merges every source by default; a
   switcher picks one OpenProject board or project, GitHub only or agents
   only, and a tick per board includes or excludes it from the merged
   view. Rejected: separate boards only.
2. **Gantt and artifacts flow in**: Gantt items and artifacts (worktrees,
   branches, images of the register) appear on the boards with their
   source.
3. **Generic rows**: rows carry `source` instead of the `github` flag;
   each source maps its states onto the shared columns.
4. **Collector cards**: a work package linked to GitHub PRs or issues
   becomes a collector card; its column comes from its slowest member and
   it shows each member as a chip with its own state. The members still
   exist in their source views; on the merged board they are hidden unless
   "show members" is on (default off). Rejected: all three always visible;
   link chips only.
5. **Link rules**: links come from OpenProject's own GitHub links and from
   references in text (`OP#123`, `wp/123-…` branches, `owner/repo#n` in a
   work package). No manual links.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔀 A · Merge"]
        A1["🧩 Rows by source, switcher and ticks"] --> A2["🔗 Link detection and collector cards"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Merge

- [x] The merged board shows agent tasks, GitHub items, work packages,
      Gantt items and artifacts, each marked with its source.
- [x] Unticking a board removes its items from the merged view only.
- [x] The switcher shows a single board or source.

### Collectors

- [x] A work package with a GitHub link shows as one collector card with a
      chip per linked PR or issue; its column is the slowest member's.
- [x] `OP#123` in a PR title links that PR to work package 123.
- [x] Members stay visible in their source view and hidden on the merged
      board until "show members" is on.

### Tests

- Unit:
  - [x] Source mapping, link detection (both rules), slowest-member column,
        member hiding, negative control without link detection.
- Integration:
  - [x] Seeded GitHub and OpenProject data produce the expected collectors.
- E2E:
  - [ ] Merged board, switcher, ticks and a collector card at 1920 and 390.
