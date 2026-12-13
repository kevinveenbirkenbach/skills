# 266 - Card Colours Tell Source and Place

## User Story

As the operator, I want each card's colour to tell me at a glance what it
is (agent, PR, issue, artifact; command, hotfix, queue job, task) and where
it belongs (owner, repository, worktree, branch), and I want the hidden eye
to switch the filtered cards in and out, so that I can sort the deck by eye
without opening a card or the filter menu.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Origin**: operator screenshots 2026-12-07. The Show filter lists
   Agents, GitHub PRs, GitHub issues and Artifacts, and the kind filter lists
   Command, Hotfix, Queue job and Task. Every card has the same background
   today. The hidden eye reads "Nothing hidden" even while the funnel badge
   shows 2 active filters, because `hiddeneye.js` counts only cards hidden by
   hand.
2. **Base colour**: a soft background tint, about 8 to 12 % opacity, with one
   muted hue per source and kind, tuned for the light and the dark theme. The
   filter menu shows the same hue as a swatch beside each checkbox. The
   colours are low in contrast and never loud: good UX first, the page must
   not look overloaded. Rejected: a stripe on the left edge, a coloured icon
   only.
3. **Four poles**: the card's upper colour layer is a gradient with four
   poles: owner top left, repository top right, worktree bottom left, branch
   bottom right. Each pole's hue comes stably from its name, out of the same
   muted palette, and fades toward the middle, so the base tint stays
   readable. Rejected: corner marks, corner dots, a gradient border.
4. **Smooth header**: the header keeps today's smooth fade into the card's
   base part. The pole colours only shape that transition, and each pole
   stays visible as its own colour at its corner even while the header fades
   into the body (operator addendum 2026-12-07).
5. **Pattern by type**: a card shows only the poles its type has. An issue or
   PR has owner and repository; a command has all four; a queue job has
   worktree and, when known, branch. A missing pole adds no colour.
6. **Where**: the Match deck and the Stream. Kanban keeps its state colour
   and gets no poles. Rejected for now: Kanban, the queue list, agents and the
   hierarchy.
7. **Hidden eye**: the eye counts the cards hidden by hand plus the cards
   the active filters hide. A click shows every card while the filters stay
   set, and the next click applies them again; the funnel badge keeps the
   filter count. "Nothing hidden" shows only when neither hides a card.
8. **Readable for every eye**: every hue keeps the text contrast at WCAG AA
   or better, and the tooltip names the source, kind and the four values, so
   colour is never the only signal.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from screenshots + choices"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🎨 A · Colours"]
        A1["🎨 Muted palette, source and kind tint"] --> A2["🧭 Four-pole gradient from names"]
        A2 --> A3["🧩 Poles per type, swatches in the filter"]
        A3 --> A4{"🧪 Unit + contrast green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["👁️ B · Hidden eye"]
        B1["👁️ Count filtered + hand-hidden, toggle"] --> B2{"🧪 E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Colours

- [x] An agent, a PR, an issue and an artifact card on the Match deck each
      carry a different tint; a command, a hotfix, a queue job and a task
      too.
- [x] Each filter menu row shows the swatch of its tint.
- [x] A command card shows four poles, an issue card two (owner, repository);
      the same owner gives the same hue on every card.
- [x] Every tinted card keeps text contrast at WCAG AA or better in both
      themes.
- [x] The header fades smoothly into the base part, and each pole's hue is
      still visible at its corner in a screenshot of both themes.
- [x] The card tooltip names source, kind, owner, repository, worktree and
      branch where known.
- [x] Kanban cards keep their state colour and show no poles.

### Hidden eye

- [x] With 2 active filters that hide 1,455 cards, the eye shows a count,
      not "Nothing hidden".
- [x] One click shows every card and keeps the funnel badge at 2; the next
      click hides them again.

### Tests

- Unit:
  - [x] the palette maps a name to a stable hue, the same name to the same
        hue, and keeps AA contrast for every hue in both themes.
  - [x] poles per type: command 4, issue and PR 2, queue job 1 or 2.
  - [x] HiddenEye.look counts the filtered cards; negative control: the old
        look returns "none" with active filters.
- Integration:
  n/a: the colours and the eye are pure browser code.
- E2E:
  - [x] Chromium at 1366 and 390 px: Match deck and Stream show the tints and
        poles; the eye toggles the filtered cards; screenshots in the light
        and the dark theme.
