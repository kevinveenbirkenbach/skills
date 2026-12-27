# 477 - Card Pages Leave After a While

## User Story

As the operator, I want the stored pages of answered cards to leave by themselves, so that
the hub does not fill the disk and nobody deletes in its folder by hand.

Evidence: on 2026-12-25 the folder of the pages held 15321 files with 4.2 GB, 3.0 GB of
them HTML pages. 655 MB were older than 30 days. The hub deletes sealed patches and whole
files once a card is answered, but never a page or a diff.

## Decisions (operator-confirmed 2026-12-25, decision 5a6afc1065288890, asked and checked by the coordinator)

1. **30 days**: the page of an answered card stays 30 days after the answer. Rejected: 90
   days; for ever.
2. **Signed answers stay for ever**, with everything that proves them.

## Decisions of the agent (operator-confirmed 2026-12-26, answer `a82d638a9dda6a29`; do not re-litigate)

1. **The clock starts with the answer**, not with the card. A card that was replaced or
   withdrawn counts from that moment. An open card keeps its page however old it is.
2. **Only the page and its diff wait 30 days**. What the hub deletes at the answer today,
   the sealed patches and the whole files, still goes at the answer. The question, the
   options, the pick, the signature and the checksum of what was shown stay for ever.
3. **The hub does it itself**, once a day and in small steps, so no page waits for it. The
   number of days is one value in the Controls. Rejected: a job of an agent, as no agent
   deletes in the store of the hub.
4. **A card whose page is gone says so** and shows question, answer and time. It is not an
   error.

At the pace of December the folder still settles at about 3.5 GB. Storing the pages
compressed would change that more than fewer days; it is not part of this document.

## Approach

```mermaid
flowchart TD
    P1["🕛 Once a day"] --> P2{"✅ Is the card answered?"}
    P2 -- "🔴 no" --> P5["📄 The page stays"]
    P2 -- "🟢 yes" --> P3{"📅 Answered more than 30 days ago?"}
    P3 -- "🔴 no" --> P5
    P3 -- "🟢 yes" --> P4["🧹 Page and diff go"]
    P4 --> P6["🔏 Question, answer and signature stay"]
```

## Acceptance Criteria

- [ ] The page and the diff of a card answered 31 days ago are gone after the daily pass, those of one answered 29 days ago are there.
- [ ] The same holds for a card that was replaced or withdrawn 31 and 29 days ago.
- [ ] The sealed patches and the whole files of a card are gone the moment it is answered.
- [ ] An open card of 60 days still opens with its page.
- [ ] The signature of an answer whose page is gone still checks out, for commit, decision, ask and rule cards.
- [ ] A review whose page is gone still counts for the commit it approved.
- [ ] Opening such a card shows question, answer, time and one line that the page is gone.
- [ ] A file nobody knows a card for goes after the same 30 days, counted from its last change.
- [ ] Another number of days in the Controls counts from the next pass on, and a smaller one needs the signature every other change of the Controls needs.
- [ ] While the pass runs on 15000 files, no answer of `/api/match` takes longer than one second.
- [ ] The first pass writes one line with the number of files and the space it freed.

### Tests

- Unit:
  - [ ] which files belong to a card, the edge at 30 days, a card without a date.
- Integration:
  - [ ] a store with open, fresh and old cards of every kind before and after the pass, then a check of every signature.
- E2E:
  - [ ] an old answered card opened from the audit page.
