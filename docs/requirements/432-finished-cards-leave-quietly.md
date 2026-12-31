# 432 - Finished Cards Leave Quietly

## User Story

The operator picks answers on five cards and signs them together. One of them
was answered in the terminal a minute earlier. Today a red "not possible"
appears, nothing is signed, and the finished card goes back to its agent with
the word to fix it. After this change that card leaves with a short friendly
line, and the other four are signed in the same click.

As the operator, I want a card that needs no answer any more to disappear by
itself, so that a finished card never looks like a mistake of mine.

## Decisions (operator-confirmed 2026-12-22; do not re-litigate)

1. **A friendly line, no error**: the card's title and the reason in plain
   words, such as "answered in the terminal" or "its session ended".
2. **The others go on**: one finished card no longer stops a release; the hub
   signs what is still open. Rejected: asking the operator to release again,
   because the second click adds nothing.
3. **Nothing goes back to the agent**: the agent has its answer already. The
   word "fix each and send a new version" stays for cards the operator sent
   back.
4. **Only a finished card is quiet**: a card that changed since the operator
   read it stays a refusal, and so does rejecting what already runs. In both
   cases the operator's answer would mean something else than they saw.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Order of the operator"] --> P2{"✅ Requirement fits?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["✍️ A · Release"]
        A1["🖊️ Sign the open cards"] --> A2{"📬 Hub refuses one?"}
        A2 -- "🟢 no" --> A5{"🧪 Tests green?"}
        A2 -- "🟡 yes, it is finished" --> A3["👋 Friendly line, card leaves"]
        A3 --> A1
        A2 -- "🔴 yes, it changed or runs" --> A4["⛔ Refusal with its reason"]
        A4 --> A5
        A5 -- "🔴 no: fix" --> A1
    end
    A5 -- "🟢 yes" --> AF{"💬 Operator feedback?"}
    AF -- "✏️ changes" --> A1
    AF -- "👍 fits" --> D1["🏁 Hand-over"]
```

## Acceptance Criteria

### Release

- [x] A release of three cards, two of them finished elsewhere, signs the
      third and shows two friendly lines and no error.
- [x] A release of finished cards only signs nothing and shows no error.
- [x] A card that is gone from the hub leaves the deck with one line, and no
      agent gets a message about it.

### Limits

- [x] A card that changed since it was read is refused with its reason, and
      nothing of that release is signed.
- [x] Rejecting a card whose command already runs is refused with its reason.
- [x] Rejecting a card that was denied already is no error.

### Tests

- [x] Unit: `tests/test_hub_release_settled.py` and
      `tests/test_hub_release_gone.py`, each with a negative control.
- [x] Integration: n/a: the hub's own answers to a second signature do not
      change; `tests/test_hub_release_settled.py` runs the page's functions
      against them.
- [x] E2E: a browser test signs two cards after one of them was answered
      elsewhere and sees one friendly line
      (`tests/e2e/test_match_release_finished_e2e.py`
      `test_two_accepted_cards_one_answered_elsewhere_give_one_friendly_line_and_one_signature`).
