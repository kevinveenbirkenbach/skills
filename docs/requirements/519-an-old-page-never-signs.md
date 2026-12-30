# 519 - An Old Page Never Signs

## User Story

The hub was updated while its page stood open in a browser tab. The operator
decides twelve cards there, signs, and reads "not signed. The hub asked to sign
something else". The page still ran the script of the hub before.

As the operator, I want an open page to notice that the hub was updated, so that
I never decide cards on a page that cannot sign them.

## Decisions (operator-confirmed 2026-12-30; do not re-litigate)

1. **The fault is repaired** (hub message `de018f3d6a4ed15c`); the operator named
   the old tab as its cause.

## Decisions of the agent (not confirmed)

1. **The state names the page script** the hub serves. Its name holds the hash of
   its content, so it changes exactly when the page does. Rejected: the version of
   the hub, which stays the same between two installs of one release.
2. **The page says it and waits.** A notice with a Reload button stays, and the
   page signs nothing, no rule either, until the operator reloads it. Decided cards
   and notes survive a reload. Rejected: a page that reloads itself, which would
   throw away a form that is not sent yet or a token that is shown once.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["🖼️ Picture of the refused release"] --> P2["🔎 Old page and new hub compared"]
    end
    P2 --> A1
    subgraph A["🔄 A · Notice the update"]
        A1["🏷️ State names the page script"] --> A4["🔔 Say it, sign nothing"]
        A4 --> A5{"🧪 Unit tests green?"}
        A5 -- "🔴 no: fix" --> A1
        A5 -- "🟢 yes" --> AF{"💬 Operator feedback after an install?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Hand-over"]
```

## Acceptance Criteria

### Page

- [x] A page whose script the hub still serves takes every state as before.
- [x] After an update it says once that it is old, with a Reload button, and the
      notice stays.
- [x] Until it is reloaded it asks the hub for no signature, of a card or a rule.
- [ ] After the next install an open page of the operator shows the notice.

### Tests

- Unit:
  - [x] `tests/test_hub_aged_page.py`
- Integration:
  - n/a: one name more in the state.
- E2E:
  - n/a: a browser test would need two hubs of different versions behind one
    address.
