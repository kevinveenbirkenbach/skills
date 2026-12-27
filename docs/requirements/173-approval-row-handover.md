# 173 - Approval Hands Over the Commit Row

## User Story

As the operator, I want a commit card's approval to create and run the
agent's commit row by itself, so that no approval dies because the agent was
not awake within 15 minutes to add the row.

## Decisions (operator-confirmed 2026-12-02; do not re-litigate)

1. **Row spec with the request**: `approval.py request --row <file.json>`
   takes the row the agent would add after the approval: `slug`, `command`,
   `dir`, `reason`. The command may write `{review}`; the hub puts the new
   review id there, so its `approval.py verify --review` step names this
   review. The hub refuses a spec `operator.py add` would refuse, at the
   request, so the agent learns it at once.
2. **Created at the click**: the hub adds the row when the operator approves
   the commit card, and the same passkey signature approves the review and
   the row (one batch; the row verifies the review, so both live 2 h, 172).
3. **Card waits for its row**: the approved card stays in Match as
   "APPROVED · ROW WAITING" (then RUNNING, then gone when the row finished;
   FAILED as in 172 when it failed). A reject sends the feedback as today and
   creates no row.
4. **Without `--row`** everything stays as today: the agent adds its row
   after `review_wait` says approved.
5. **Callers**: `kvb-git-diff` passes `--row` whenever the calling skill
   commits through an operator row; core's commit flow (card_row.py) is told
   by radio once this lands.
6. **Order**: after 177, before 174.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📨 A · Spec with the request"]
        A1["🧩 --row, {review}, validation, stored on the review"] --> A2{"🧪 Unit green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🖱️ B · Row at the click"]
        B1["🧩 approve adds the row, one signature for both"] --> B2{"🧪 Unit and integration green?"}
        B2 -- "🔴 no: fix" --> B1
    end
    B2 -- "🟢 yes" --> C1
    subgraph C["⏳ C · Card waits"]
        C1["🧩 APPROVED · ROW WAITING, RUNNING, FAILED, gone"] --> C2{"🧪 E2E green?"}
        C2 -- "🔴 no: fix" --> C1
        C2 -- "🟢 yes" --> CF{"💬 Operator feedback with screenshots?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Request

- [x] `approval.py request --row spec.json` stores the spec on the review;
      `{review}` in its command becomes the review id.
- [x] A spec `operator.py add` refuses (missing dir, control character, pipe)
      makes the request fail with that reason; no review is created.

### Click

- [x] Approving the commit card adds `operator/<slug>` with the spec's
      command, dir and reason, the agent as its holder.
- [x] One passkey signature approves review and row; the runner runs the row
      without a second approval.
- [x] Rejecting the card creates no row.

### Card

- [x] After the approval the card shows APPROVED · ROW WAITING, then
      RUNNING, and leaves Match once the row's job succeeded.
- [x] A failed row keeps the card as FAILED with its cause (172).

### Tests

- Unit:
  - [x] `approval.py request --row`: substitution and refusals.
  - [x] The approve path adds the row once and signs both items.
- Integration:
  - [x] Hub test: review with a row spec, approve, the register holds the
        row and the runner job sees it approved.
- E2E:
  - [x] `test_match_row_handover_e2e.py`: approve a commit card with a row
        spec at 1920 and 390 px; the card reads APPROVED · ROW WAITING;
        screenshots for the operator.
