# 424 - Merge a Round With One Signature

## User Story

Fifteen agents in the cloud hand in fifteen pull requests, and one person
has to say yes to each of them on its own card. After this change they get
one card with a line per pull request: what it brings, what the check of a
second model says, whether the tests are green and how risky it is. They tick
what goes in, sign once, and everything ticked is merged one after the other.

As the operator, I want one card per round of pull requests, so that good
work goes in within a minute and nothing red can slip through.

## Decisions (operator-confirmed 2026-12-22, order of message `715e3e97ec2e9b71` through the coordinator; do not re-litigate)

1. **One card per round**: a decision card with ticks (414), one tick per
   pull request, one passkey signature for all of them. Rejected: one Merge
   card per pull request for a round (207 stays for a single one).
2. **Only what is green can be ticked**: the merge gate of 214 decides. A
   pull request it holds is named under the question with its reason in plain
   words and has no tick. Rejected: a tick the operator could set at their own
   risk.
3. **No detailed look needed**: every line carries the verdict of a model that
   did not write the change. A pull request without one is refused before the
   card exists.
4. **The signature binds the commit**: a tick merges exactly the commit the
   card showed. A branch that moved is not merged and comes back in the next
   round.
5. **The gate runs twice**, for the card and again right before the merge,
   because hours can lie between them.
6. **Drafts stay drafts until the merge**: agents never mark a pull request
   ready, since some repositories merge a ready one by themselves. The tick
   lifts the draft, waits for checks that start with it, merges, and puts the
   draft back when it does not merge.
7. **Only the installed script runs**: a card never names a script an agent
   can still change.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Order of the operator"] --> P2{"✅ Requirement fits?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🃏 A · Card"]
        A1["📥 List of pull requests with benefit, verdict and risk"] --> A2["🚦 Merge gate per pull request"]
        A2 --> A3["☑️ Green ones as ticks, the others named with their reason"]
        A3 --> A4{"🧪 The hub takes the card as printed?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🔀 B · Merge"]
        B1["🔑 One signature"] --> B2["🚦 Gate again at the signed commit"]
        B2 --> B3["📤 Lift the draft, wait for checks, merge"]
        B3 --> B4{"🧪 Merged?"}
        B4 -- "🔴 no: draft again, reason" --> A1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback on the first round?"}
        BF -- "✏️ changes" --> A3
    end
    BF -- "👍 fits" --> D1["🏁 Hand-over"]
```

## Acceptance Criteria

### Card

- [x] `merge_round.py card` prints the arguments of one `decision_request`
      that the hub accepts unchanged.
- [x] Each tick shows benefit, verdict, number of green checks, size and
      risk on one line.
- [x] A pull request with a red or running check, a conflict or an open
      comment has no tick and is named with that reason.
- [x] A red check beyond the first hundred is seen, and a pull request with
      more than a hundred threads, comments or reviews has no tick.
- [x] A tick that goes into another branch than the default one says which.
- [x] High risk and a pull request without any check can be ticked, but are
      never recommended.
- [x] More than 12 ready pull requests, a missing verdict or a script that is
      not installed stop the card.

### Merge

- [x] A tick merges the signed commit into the branch the card showed and
      nothing else; a moved branch or a changed target changes nothing.
- [x] A draft that does not merge is a draft again, and the reason is in the
      result.
- [x] A pull request that GitHub merged by itself in the meantime counts as
      merged; at another commit or into another branch it does not.
- [ ] One round of real cloud pull requests is merged with one signature.

### Tests

- Unit:
  - [x] `tests/test_merge_round.py`: every reason, the limits, moved heads,
        checks that start late, a base that moved; negative controls.
- Integration:
  - [x] the card passes the hub's own check of a decision with ticks and
        rows.
- E2E:
  - n/a: the card is the decision card of 414, whose browser tests cover it.
