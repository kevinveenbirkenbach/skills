# 478 - A Card From Memory Needs No Place in the Queue

## User Story

As the operator, I want a commit card whose checks are all answered already to appear at
once, so that a finished change does not wait behind jobs that take hours.

Evidence: on 2026-12-24 the script review of a change ended clean at 19:36 UTC, and its card
still stood in the queue behind long scans when it was given up at about 20:15. A repeated scan of 197
files whose answers are kept takes 0 seconds.

## Decisions of the agent (operator-confirmed 2026-12-26, answer `a82d638a9dda6a29`; do not re-litigate)

1. **Ask the memory first**: before a card is prepared, the kept answers of the security
   scan are looked up. When every file of the change has one, the card is made at once and
   takes no place. When one is missing, the whole step waits in the queue as today.
2. **The same check, not a smaller one**: the numbers on the card come from the same
   command and the same kept findings in both cases. Nothing is skipped, only the wait.
3. **Rejected**: a lane of its own for cards, as a card that has to scan loads the machine
   like any scan; a flag the agent sets, as nobody should have to know what is kept.

## Approach

```mermaid
flowchart TD
    C1["📝 Agent asks for a commit card"] --> C2{"🧠 Every file has a kept answer?"}
    C2 -- "🟢 yes" --> C4["🃏 Card is made at once"]
    C2 -- "🔴 no" --> C3["⏳ Wait for a place, scan what is missing"]
    C3 --> C4
```

## Acceptance Criteria

- [x] A card for a change whose files all have a kept answer is made while the queue grants nothing (`tests/test_card_from_memory.py`).
- [x] With one file changed after the scan, the same call waits for a place and scans what the memory lacks, no file more (`tests/test_card_from_memory.py`).
- [x] Once the kept answers have run out, the same call waits and scans (`tests/test_card_from_memory.py`).
- [x] Both cards name the same number of findings for the same staged tree (`tests/test_card_from_memory.py` compares the whole block).
- [x] A store of kept answers that cannot be read counts as nothing kept, so the call waits and scans (`tests/test_card_from_memory.py`).
- [x] The page on commit cards says when a card waits and when it does not (`skills/kvb-git-commit-no-verify/SKILL.md` step 2, `skills/kvb-check-score/reference.md`).

### Tests

- Unit:
  - [x] all kept, one missing and a broken store each lead to the right way (`tests/test_block.py` `TestPlace`, `tests/test_security_shelf.py`).
- Integration:
  - [x] a card with a queue that grants nothing, and the same card after one file changed (`tests/test_card_from_memory.py`).
- E2E: n/a: no page changes.
