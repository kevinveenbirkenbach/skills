# 476 - The Queue Knows What Is Short

## User Story

As the operator, I want a row that frees disk space to start on a full disk, and I want to
see beside a waiting job which programs keep it waiting, so that nothing stands still
without a visible reason.

Evidence: the need of a row is learned only once its command ran five times. Until then it
books the disk of its kind, also when it only deletes, so on a full disk the clean-up waits
behind the disk rule. The five busiest programs outside the queue already stand on the
panel Machine, but not where a job waits for the processor.

## Decisions (operator-confirmed 2026-12-25, decision 5a6afc1065288890, asked and checked by the coordinator)

1. **Name them, end nothing**: the hub names the five programs outside the queue that take
   the most processor time. Rejected: a button to end each of them.

## Decisions of the agent (operator-confirmed 2026-12-26, answer `a82d638a9dda6a29`; do not re-litigate)

1. **A row can say what it needs**: `operator.py add` takes the disk need in GB. Without it
   everything stays as today: the learned need after five runs, the need of its kind before.
2. **A need of 0 passes the rule for a full disk**, but not the rules for memory and
   processor. The card shows the stated need, so nobody passes the rule unseen.
3. **One list, a second place**: the page of the queue shows the list of the panel Machine
   while a job waits for the processor. Nothing is measured twice, and as there only names
   are shown, never a command line.

## Approach

```mermaid
flowchart TD
    D1["🙋 Row is added"] --> D2{"💾 Need stated?"}
    D2 -- "🟢 yes" --> D3["📌 This need is booked and shown on the card"]
    D2 -- "🔴 no" --> D4["📚 Learned need or need of the kind, as today"]
    D3 --> D5{"🧹 Is it 0?"}
    D5 -- "🟢 yes" --> D6["▶️ The rule for a full disk does not hold it back"]
    P1["🔥 A job waits for the processor"] --> P2["📊 The five busiest programs stand beside it"]
```

## Acceptance Criteria

- [x] On a disk above its limit a row with a stated need of 0 starts, one with a stated need of 5 GB waits.
- [x] On the same disk a row without a stated need waits as today.
- [x] A row with a need of 0 still waits for memory and for the processor.
- [x] The card of a row shows a stated need, and none when nothing was stated.
- [x] The approval signs the need the card showed; a row whose need changed after it does not start.
- [x] `operator.py add` refuses a negative need and one that is no whole number.
- [x] While a job waits for the processor, the page of the queue shows the same five names and shares as the panel Machine.
- [x] Nothing on the page ends a program.

### Tests

- Unit:
  - [x] a stated need of 0, of 5, none, a wrong one, and a need changed after the approval: `tests/test_hub_stated_need.py`, `tests/test_operator_kind.py`; the five names and the need on the queue page: `tests/test_hub_queue_waits.py`.
- Integration:
  - [x] a queue on a full disk with the three rows: `tests/kvb_org_queue/test_stated_need.py`.
- E2E:
  - [x] the five names beside a waiting job, on a wide and a narrow screen: `tests/e2e/test_queue_busiest_e2e.py`.
  - [x] the stated need on the card, on a wide and a narrow screen: `tests/e2e/test_row_need_waits_e2e.py`.
