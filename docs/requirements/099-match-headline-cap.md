# 099 - Match Card Headline Capped at 120 Characters

## User Story

As the operator, I want a Match card's headline cut to a fixed length while
its code box keeps the whole command, so that a long command does not fill
the card before I see its place, kind and buttons.

## Decisions (operator-confirmed 2026-11-28; do not re-litigate)

1. **Cut on the hub**: every Match card's `title` is at most 120 characters,
   cut at the last word boundary before the limit and ended with "…"; the
   headline, the peek row, the release card row, the reject sheet and every
   toast use it. Rejected: a heuristic summary (program, subcommand, first
   argument); a CSS line-clamp that leaves toasts and the release card long.
2. **Whole text stays**: the code box keeps the full `command`, and the
   headline's tooltip names the full title when it was cut.
3. **Binding unchanged**: the card hash is computed from the uncut title and
   command, so cutting changes no signature and no stale check.

## Decisions (operator-confirmed 2026-12-30; do not re-litigate)

1. **The title of a command card is no command**: it says in short what the click
   does, and costs few tokens (operator chat, with a picture of the card). This
   replaces decision 1 of 2026-11-28 for command cards with a reason.

## Decisions of the agent (not confirmed)

1. **The title is the first sentence of the row's reason**, cut like any title.
   The agent wrote it already, so it costs no token. Rejected: a small model that
   sums up the command, which costs tokens per card and can say something wrong
   above a button that signs.
2. **Nothing is said twice**: the reason below the title leaves that sentence out,
   unless the title had to shorten it or dropped its link, code or bold marks.
   A reason of more than eight lines scrolls, so the command stays near.
3. **Without a reason** the command stays the title.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["✂️ A · Headline cap"]
        A1["✂️ headline() cuts every card title"] --> A2["🏷️ Tooltip with the full title"]
        A2 --> A3{"🧪 Unit tests green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Cap

- [x] A command card whose command has 900 characters carries a `title` of
      at most 120 characters ending in "…" and its full `command`.
- [x] A title of 120 characters or fewer stays unchanged.
- [x] A word longer than the limit is cut inside the word.
- [x] The card hash of a long command is the same as before the cap.

### Page

- [x] The headline of a cut card has a tooltip with the full title.

### Command cards

- [x] A command card with a reason has its first sentence as title and the command
      only in its box.
- [x] A version number or a short form such as "z. B." does not end the sentence.
- [x] What the passkey signs stays the command, not the title.

### Tests

- Unit:
  - [x] `headline()` on short, long, single-word and exact-limit titles.
  - [x] `tests/test_hub_match_reason.py`: the reason without the title's sentence.
- Integration:
  - [x] A command card from the hub's Match view carries the sentence of its
        reason as title and the full command.
- E2E:
  - [x] `tests/e2e/test_match_review_e2e.py`: title, reason and command of a row in
        a real browser.
