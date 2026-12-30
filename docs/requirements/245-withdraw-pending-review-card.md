# 245 - Withdraw a pending review card

## User Story

As an agent, I want to pull back a review card I sent before the operator
decides on it, so that the operator never spends a review on a change I
already know is incomplete or wrong.

## Decisions (operator-confirmed 2026-12-06; do not re-litigate)

1. **Origin**: Main 2.0's card e0287e37 (PR 3553) turned out incomplete
   after it was sent; only a new card of the same worktree and branch
   (supersede) or the operator's Deny could clear it, and the operator
   cancelled it by hand (operator order relayed by Main 2.0, 2026-12-06
   ~18:15).
2. **A withdraw token proves the sender**: `approval.py request` and the
   MCP `review_request` answer with a random `withdraw_token` (128 bit, 32
   characters, short enough to stay readable in the console; operator pick
   2026-12-09); the hub keeps only its sha256 on the review. For a card sent
   through an operator row the token stands in the row's console output,
   which the sending agent reads from the hub's job log. Withdraw needs the
   token. Any agent that reads the Stream could withdraw another agent's
   card; the card then shows as withdrawn with its reason, can never be
   approved, and its owner asks again (operator pick 2026-12-09). Rejected:
   matching the self-declared agent name (any local agent could claim
   another's), binding to the MCP session (cards sent through CLI rows,
   today's commit path, could not be withdrawn).
3. **Interfaces**: `approval.py withdraw --review <id> --token <token>
   --reason <text>` and the MCP tool `review_withdraw` with `id`, `token`
   and `reason`. The reason is required, one line of at most 300 visible
   characters (the hub's visible-text check).
4. **Pending only, atomic**: withdraw is the transition pending to
   `withdrawn` through the store's existing pending-only transition
   (`ledger.decide`), with `withdrawn_reason` and `decided` set. A card
   already approved, denied, superseded, expired or withdrawn answers 409
   with its state; an approved card stays approved, and the agent asks the
   operator instead.
5. **Nothing runs from a withdrawn card**: no commit row is added for it,
   `approval.py commit --review <id>` and `verify` refuse it as not
   approved, and its sealed patches and whole files are deleted as for
   every card that leaves pending.
6. **Leaves deck and shows a toast**: the card leaves Waits on Operator
   and the Match deck at once; an open hub shows the toast `withdrawn by
   <agent>: <reason>`; the history keeps the card as withdrawn with its
   reason. No radio message. Rejected: an extra radio post per withdraw
   (noise), a silent removal (a card under review would vanish without
   cause).
7. **Status**: `review_status`, `review_wait` and the review page report
   `withdrawn` with the reason; `review_wait` returns on it like on any
   decision.
8. **Out of scope**: ask and rule cards; withdrawing an approved card; a
   token for cards sent before this change (they keep supersede and Deny).
   Decision cards were out of scope too until issue 108, see below.

## Decision cards (issue 108)

- **The bound name proves the asker**: the MCP tool `decision_withdraw`
  (`id`, `reason`) takes a decision back for the session whose key the
  operator bound to the name that asked it (325); no token is needed,
  since `decision_request` runs under that name only. Another name, an
  unbound and an unsigned session are refused. A question the permission
  hook, a cloud agent or a principal asked closes through its own door.
- **Pending only**: an answered, expired or withdrawn decision stays as it
  is. A signed answer inside its undo window counts as answered; the undo
  makes the card withdrawable again. Of an answer and a withdraw that
  race, exactly one is taken.
- **Replace**: `decision_request` takes `replaces`, the id of the asker's
  own open decision. The old card is withdrawn with the reason `replaced
  by decision <id>` in the moment the new one is listed. When the old one
  cannot be taken back, nothing is asked.
- **The operator sees it**: the card leaves the deck, an open hub shows
  the toast `withdrawn by <agent>: <reason>`, and the Stream keeps the
  card as withdrawn with agent, reason and time.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔑 A · Token and transition"]
        A1["🎟️ Request answers with a withdraw token, hub stores its sha256"] --> A2["↩️ withdraw: token check, pending to withdrawn with reason"]
        A2 --> A3["🖥️ approval.py withdraw and MCP review_withdraw"]
        A3 --> A4{"🧪 Unit and integration green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🃏 B · Hub view"]
        B1["🫥 Card leaves Waits and the Match deck"] --> B2["🔔 Toast and history row with the reason"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Token

- [x] `approval.py request` and `review_request` answer with a
      `withdraw_token` of 32 hex characters (operator pick 2026-12-09);
      `reviews.json` holds its sha256 only, never the token.
- [x] A row-sent card's token stands in that row's console output
      (operator pick 2026-12-09).

### Withdraw

- [x] `approval.py withdraw` with the right token and a reason turns a
      pending card `withdrawn`, with `withdrawn_reason` and `decided` set.
- [x] A wrong or missing token answers 403 and leaves the card pending.
- [x] A missing, multi-line or over-long reason answers 400.
- [x] Withdrawing an approved, denied, superseded, expired or withdrawn
      card answers 409 with its state and changes nothing.
- [x] An approval racing a withdraw ends with exactly one of the two.

### After the withdraw

- [x] No commit row is added for a withdrawn card; `approval.py commit
      --review <id>` and `verify` refuse it.
- [x] Its sealed patches and whole files are gone from the pages folder.
- [x] `review_status` and `review_wait` report `withdrawn` and the reason.

### Hub

- [x] The card leaves Waits on Operator and the Match deck within one
      poll.
- [ ] An open hub shows `withdrawn by <agent>: <reason>`. Open again: a card
      taken back over HTTP, as `approval.py withdraw` does, reads `withdrawn
      by token over HTTP`, since the token names no agent (decision 2).
- [x] The history lists the card as withdrawn with its reason.

### Decision cards

- [x] The asking agent withdraws its open decision with a one-line reason;
      the card leaves the deck and the Stream shows agent, reason and time.
- [x] Another agent, an unbound and an unsigned session change nothing.
- [x] An answered decision, an answer in its undo window included, stays.
- [x] A decision that names another one in `replaces` takes its place; a
      card that cannot be taken back refuses the new one.

### Tests

- Unit:
  - [x] token digest stored, token check, reason validation, the pending
        only transition; negative control: without the token check a
        wrong token withdraws.
- Integration:
  - [x] hub API: request, withdraw, 403, 409 after approval, commit
        refused after withdraw, `review_wait` returns `withdrawn`.
- E2E:
  - [x] Chromium at 1366 and 390 px: a pending card in the Match deck,
        withdrawn through the API, leaves the deck and the toast shows the
        agent and reason.
