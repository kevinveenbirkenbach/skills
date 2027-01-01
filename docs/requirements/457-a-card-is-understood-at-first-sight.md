# 457 - A Card Is Understood at First Sight

## User Story

Five lines reported cards that were misunderstood or asked twice: too many
points, the state hidden in the middle, an old CI number on a merge card, two
agents asking the same question.

As the operator, I want a card to say in its first line what is the case and
what my click takes away, so that I decide in seconds and once.

## Decisions (order of the operator through EOC, 2026-12-23; do not re-litigate)

1. **Cards are short and simple**, one or two sentences, the careful choice
   first.
2. **A card names what it takes away** in its first lines.

## Decisions of the agent (not confirmed)

1. **The tool refuses, the reader does not have to**: more than three points, a
   first line above 120 characters, an option without a line of consequence and
   a missing "takes away" for a deletion, a merge or an install are refused with
   the reason.
2. **Looking first**: before a card is added, the tool shows the open cards and
   those of the last three days on the same repository, pull request or
   requirement. The agent sends with `--also <id>` when it still wants to.
   Without it the card is refused.
3. **Live numbers on a merge card**: the checks of the pull request are read when
   the card is opened, not when it was made, with the time of reading.
4. **Idea first, then built**: a card for a new mechanism names no finished code.
   Its options are ideas with one line each.
5. **A step outside the hub is checked before it counts as done**: a card that
   asks for one names what the tool reads to see it.
6. Nothing here changes what a signature means.

## Approach

```mermaid
flowchart TD
    A1["🤖 Agent writes a card"] --> A2{"📏 Three points, short first line, consequence?"}
    A2 -- "no" --> A3["↩️ Refused with the reason"]
    A2 -- "yes" --> A4{"👀 Same subject open or recent?"}
    A4 -- "yes, no --also" --> A3
    A4 -- "no" --> B1["🃏 Card"]
    B1 --> B2["🔢 Live numbers when opened"]
```

## Acceptance Criteria

- [x] Four points, a long first line, an option without a consequence and a
      deletion without "takes away" are refused, each with its own reason; for
      14 days after the hub first started with the rules the answer names them
      and the card still goes through.
      (`tests/test_card_rules.py`)
- [x] A second card on the same pull request is refused and names the first; with
      `--also`, the argument `also` of `decision_request`, it goes through.
      (`tests/test_card_rules.py`)
- [x] A merge card shows the checks as they are at the moment of opening, and the
      time; when GitHub does not answer it says how old the numbers are.
      A skipped check is named as skipped, never as passed.
      (`tests/test_live_checks.py`, `tests/e2e/test_live_checks_e2e.py`)
- [x] A card of today that follows the rules goes through unchanged.
      (`tests/test_card_rules.py`, `tests/test_merge_round.py`)

### Tests

- Unit: each rule with its negative control; the search for the same subject.
- Integration: a stub of the GitHub API with numbers that change.
- E2E: a merge card opened twice shows the new number; screenshots at 1920 and
  390.
