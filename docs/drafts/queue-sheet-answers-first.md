# The Queue Sheet Answers First

## User Story

The operator wonders why a queued job does not start, and the sheet of the
job begins with its resources while the answer stands below them. The sheet
begins with how long the job has waited, how long it still takes and why.
One click answers the question, without scrolling.

As the operator, I want the sheet of a queue job to start with waited, time
left and reason, so that one click tells me why it waits and how long.

Measured on commit `895030c` at 1366×768 with the test data: the sheet
stands 1.2 s after the click; the resource block and three time rows come
first; "Why here" starts at the lower edge of the window; the sheet prints
the word "null" while nothing is staged; it names the ETA twice, from two
sources. The test data has no resource values, so its rows read "–"; the
real queue fills them, and they still stand above the answer.

## Decisions (proposed; the operator confirms or changes them)

1. **Order of the sheet:** state, then Waited, ETA, Reason and Why here,
   then the raw reason, then resources and the rest.
   - Rejected: the ETA on the card, or a reason of two lines there (299
     keeps the card minimal, with a one-line reason).
2. **One ETA:** the sheet names it once.
3. **No "null":** `queueSheetTune()` in
   `orchestrator/templates/queue/sheet.js` passes on only the parts that
   exist; `queueCardFoot()` returns `null` while nothing is staged.
4. **No row without a value:** a row whose value is missing is not drawn;
   a waiting job has no "Running since".

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Operator reads the draft"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧹 A · Faults"]
        A1["🚫 Drop the null and the second ETA"] --> A2{"🧪 Unit green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🧾 B · Order"]
        B1["⬆️ Answer first"] --> B2["🧽 Rows without a value out"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
    end
    B3 -- "🟢 yes" --> C1{"💬 Operator feedback with screenshots?"}
    C1 -- "✏️ changes" --> B1
    C1 -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

- [ ] At 1366×768 the open sheet of a waiting job shows Waited, ETA, Reason
      and the first line of Why here inside the window without scrolling.
- [ ] The sheet holds no text "null", and the label "ETA" stands once.
- [ ] For a waiting job no row shows "–" as its only value.
- [ ] At 390×844 the order is the same and the sheet does not scroll
      sideways.
- [ ] The queue cards are unchanged: one line of reason, cut with an
      ellipsis (299).

### Tests

- Unit:
  - [ ] The sheet's parts for a waiting job with and without staged
        changes: no "null", one ETA, the order of the rows.
- E2E:
  - [ ] The criteria above at 1366×768 and 390×844, measured in Chromium.
