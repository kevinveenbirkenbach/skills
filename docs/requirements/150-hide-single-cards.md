# 150 - Hide Single Cards

## User Story

As the operator, I want to hide a single Match card with an eye at its top
right corner and bring it back later, so that cards I do not want to see
now stop taking the front.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **Eye on the card**: an eye button at the top right corner of every
   Match card hides that card.
2. **Show hidden in the funnel**: the funnel menu (req 142) has a switch
   "Show hidden cards"; with it on, hidden cards return, marked as hidden.
3. **Eye brings it back**: on a hidden card the eye (crossed) unhides it.
4. **Per browser, by card identity**: hidden cards are stored per browser;
   a card that changes (new hash) shows again.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["👁️ A · Hide"]
        A1["🙈 Eye hides, funnel switch shows hidden"] --> A2{"🧪 Unit and E2E green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Hide

- [ ] Every Match card shows an eye at its top right corner; a click hides
      the card and the hidden count in the head grows by one.
- [x] The funnel switch "Show hidden cards" brings hidden cards back,
      marked as hidden with a crossed eye.
- [x] A click on the crossed eye unhides the card.
- [x] A hidden card whose hash changes shows again.

### Tests

- Unit:
  - [x] Hide, unhide, show-hidden switch, hash change, negative control
        with the hash ignored.
- Integration:
  - n/a: stored per browser.
- E2E:
  - [ ] Eye, switch and unhide on the Match page and the Home tile at 1920
        and 390.
