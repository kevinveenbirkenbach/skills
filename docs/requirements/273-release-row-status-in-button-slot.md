# 273 - Release Row Status Sits Where the Button Sits

## User Story

As the operator, I want a released row's state to sit in the same place and
shape as the decision button it replaced, with a moving hourglass while it
runs, so that the release card reads as one calm column and a running job is
recognisable at a glance.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Origin**: operator screenshots 2026-12-07 of the release card. The
   `⏳ Runs` chip sits right after the title, far left of the `Accept` select
   of the undecided rows, and every chip carries a leading dot.
2. **Same slot, same shape**: the state of a released row (Signing, Runs,
   Done, Exit N) renders as a pill of the decision select's size in the
   decision column, right-aligned like it; it is not clickable and has no
   hover or focus state of a button.
3. **Moving hourglass**: Runs shows the hub's existing hourglass animation
   scaled to about 16 px; Signing, Done and Exit N stay static. Reduced motion
   (`.calm`, `prefers-reduced-motion`) stops the hourglass. Rejected: a
   shimmer band, a ring spinner.
4. **No dots**: the leading dot goes from every chip of the release card and
   the deck: kind chips (Command, Decision, Commit, Ask, Rule), the decision
   select and the state pill.
5. **Order**: hub line, right after 272.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from operator screenshots"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🎛️ A · State pill"]
        A1["📐 State pill in the decision column, select size"] --> A2["⏳ Mini hourglass for Runs, static others"]
        A2 --> A3["🧽 Dots removed from all chips"]
        A3 --> A4{"🧪 Unit + E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Pill

- [x] On the release card, the right edge of a released row's state pill and
      of an undecided row's decision select lie on the same x (±2 px) at 1366
      and 390 px.
- [x] The state pill has the select's height (±2 px), carries no `button`
      role and ignores clicks and keys.
- [x] A Runs pill shows the animated hourglass; Signing, Done and Exit N
      show no animation.
- [x] With `.calm` set, the Runs hourglass has `animation-name: none`.

### Dots

- [x] No kind chip, decision select or state pill on the release card or in
      the deck renders a leading dot (no `::before` dot, no dot glyph).

### Tests

- Unit:
  - [x] `ReleaseStates` gives every row state a pill name and marks only
        `runs` as moving; negative control: `runs` without the moving mark
        fails the test.
- Integration:
  n/a: browser layout only.
- E2E:
  - [x] Chromium at 1366 and 390 px: a release card with one running row and
        one undecided row; assert the aligned right edges, equal heights, the
        animation on Runs, no dots; screenshots.
