# 125 - GitHub Match Cards with Skip Rules

## User Story

As the operator, I want the GitHub items that wait on me as Match cards,
with rules that keep noise out of the deck, so that I work through PRs as
fast as agent approvals without being flooded.

## Decisions (operator-confirmed 2026-11-29; do not re-litigate)

1. **Cards for what waits on me**: PRs requesting my review, my PRs with a
   new review, comment or red check, and issues or PRs that mention or
   assign me become Match cards; the sources of 124 switched on add their
   items too. Rejected: every open PR or every item as a card by default.
2. **Macro and micro**: a PR card shows title, repo, author, checks,
   reviews and the file list; focus mode (123) pages through its files.
3. **Skip rules** under Stream › Rules/Controls: a rule matches on repo
   glob, author (bots included), title regex, label, draft, base branch,
   check state and age, and only keeps the item out of the Match deck; the
   Tasks overview keeps it with a `skipped by <rule>` tag. An optional
   `until` (checks green, new review, new commit, N days) brings it back.
   Rejected: hiding items everywhere; a muted pile.
4. **Starting rules** (editable): bot PRs (dependabot, renovate,
   github-actions) until checks green; drafts until ready; my own PRs
   without news until a new review, comment or red check.
5. **Filter panel**: the 097 show filter becomes a visible panel on the
   Match head (right-click stays) with a Source group `Agents | GitHub PRs
   | GitHub issues` next to the kinds and states.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🃏 A · Cards and rules"]
        A1["🃏 PR and issue cards"] --> A2["🚦 Skip rules with until"]
        A2 --> A3["🎛️ Filter panel with Source"]
        A3 --> A4{"🧪 Unit and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Cards

- [ ] A fixture PR requesting my review shows as a Match card with
      checks, reviews and files; Enter opens focus mode over its files.
- [x] A fixture PR that waits on nobody shows no card.

### Rules

- [ ] A dependabot PR with red checks has no card and shows `skipped by
      Bot PRs` in Tasks; once its checks turn green the card appears.
- [ ] A title-regex rule added in Controls skips the matching PR at the
      next refresh.

### Filter

- [ ] The Match head panel unticks `GitHub PRs` and the deck shows only
      agent cards; a reload keeps the choice.

### Tests

- Unit:
  - [x] Waits-on-me logic, rule matching with until, the Source filter
        (python and node).
- Integration:
  - [x] Cards built from a fixture `github.json` through the hub API.
- E2E:
  - [ ] A Match spec with fixtures checks cards, a skip rule, its until
        and the Source filter.
