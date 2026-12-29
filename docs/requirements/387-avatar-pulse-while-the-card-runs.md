# 387 - Avatar Pulse While the Card Runs

## User Story

As the operator, I want a card's avatar in the Match view to pulse green
inward while that card's own work runs, so that I see at a glance which
cards are busy, without mixing in anything else its agent does.

## Decisions (operator-confirmed 2026-12-16; do not re-litigate)

1. **Hub runs and the card's CI count** (pick 785c6ee2): a card runs while
   its handed operator row or its queue job (held under the card's task) is
   running, or while a GitHub check run on the card's branch or pull
   request head is queued or in progress. The hub reads the check runs per
   card, cached, and keeps within the public rate limit. Rejected: hub runs
   only (CI would not pulse); an agent heartbeat per card (trusts the
   agent's word); all three (adds the heartbeat's trust problem).
2. **One shared inset pulse on the carousel and the card head** (pick
   d6eee00b): the pulse is the inward `lub-dub-glow` of requirement 381,
   shown on the card's avatar in the bottom row and on the big avatar at
   the top of that card when it is open. Rejected: carousel only; a second
   green ring animation next to 381's.
3. **Only this card's work**: another card of the same agent running, or
   the agent being busy elsewhere, never makes this card's avatar pulse.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛰️ A · Running state per card"]
        A1["🔎 card.running from handed row, queue job and CI check runs"] --> A2{"🧪 Unit + integration green, negative control red on base?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["💓 B · Pulse"]
        B1["🎨 381 inset pulse on carousel avatar and card head"] --> B2{"🧪 E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit card, install from local"]
```

## Acceptance Criteria

### Running state

- [x] A card whose handed operator row is running is served with
      `running: true` by `/api/match` (integration).
      (`tests/test_hub_card_work.py`, a run that waits for typed input
      included)
- [x] A card whose queue job under its task is active is served with
      `running: true` (integration).
      (`tests/test_hub_card_work.py`)
- [x] A card whose branch or pull request head has a check run `queued` or
      `in_progress` is served with `running: true`; with every check run
      `completed` it is `false` (integration, GitHub answer stubbed).
      (`tests/test_hub_card_work.py` with the host's feed,
      `tests/test_github_checks.py` with GitHub's answer stubbed)
- [x] A card whose agent has another card or row running, but whose own
      row, job and checks are idle, is served with `running: false`
      (integration).
      (`tests/test_hub_card_work.py`)
- [x] Check runs are fetched at most once per branch head per cache window,
      and a rate-limit or network error leaves `running` from the hub
      sources only, without an error card (unit).
      (`tests/test_github_checks.py` and `tests/test_hub_card_work.py`)

### Pulse

- [x] The carousel avatar of a running card carries the working class whose
      animation is `lub-dub-glow`; an idle card's avatar does not (E2E).
      (`tests/e2e/test_match_working_avatar_e2e.py`; the class lies on a layer
      over the picture, which would hide an inset shadow under it)
- [x] The open card's head avatar carries the same class while that card
      runs (E2E).
      (`tests/e2e/test_match_working_avatar_e2e.py`)
- [x] Every `box-shadow` the avatar shows during the pulse is `inset`, and
      the avatar's and its neighbours' `getBoundingClientRect()` stay equal
      over a full beat (E2E box probe).
      (`tests/e2e/test_match_working_avatar_e2e.py`)
- [x] The pulse stops within one poll after the card's work ends (E2E).
      (`tests/e2e/test_match_working_avatar_e2e.py`)

### Tests

- Unit: the running state from the three sources and the cache and
  rate-limit fallback; a negative control proving the tests fail on the
  base code.
- Integration: `/api/match` serves `running` per card for each source,
  with GitHub stubbed.
- E2E: one Chromium spec for the carousel and the card head, with
  screenshots of a running and an idle card for the operator's feedback
  checkpoint.
