# 243 - Line comments: blocker, follow-up or feedback

## User Story

As the operator, I want to mark each code comment as a blocker, a
follow-up or feedback, so that a change with a small gap is committed and
released now while its fix comes in the agent's next iteration.

## Decisions (operator-confirmed 2026-12-05; do not re-litigate)

1. **Segmented switch per comment, default Blocker** (card
   e5a0d531c8298465): every line comment field (right-click on code) shows
   `[Blocker | Follow-up | Feedback]`, Blocker preselected; a saved comment
   carries a red, amber or grey chip. The same in every diff view: Match,
   the review page and Tasks. Rejected: a kind chosen by emoji prefix
   (hidden, easy to miss), one switch per card (a blocker and follow-ups
   cannot share a card).
2. **A blocker keeps Grant grey**: while a card holds at least one blocker,
   Grant or Accept is disabled and reads `Grant (N blockers)`, its tooltip
   naming them; Deny sends the blockers as the reason by call, as line
   comments do today. A bulk grant skips such cards.
3. **Follow-up becomes a call and a register task** (card
   1a877418e2fa39df): on Grant, each follow-up becomes a `kvb-org-rasci`
   task of the card's agent, `follow/<card>-<n>`, text
   `path:line: comment`, linked to the granted commit or review; the agent
   gets one radio call listing them as the work of its next iteration.
   Rejected: a GitHub issue per follow-up (slower, public noise), a hub
   list only (nothing reaches the agent).
4. **Feedback goes out after Grant by post**, as every line comment does
   today.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["💡 Brainstorm + cards"] --> P2["📋 Decisions"] --> P3{"✅ Operator approves?"}
        P3 -- "✏️ corrections" --> P1
    end
    P3 -- "🤖 yes" --> A1
    subgraph A["🏷️ A · Comment kinds"]
        A1["🔀 Switch in the comment field, kind on each mark, chip"] --> A2["🚫 Grant gate and bulk skip on blockers"]
        A2 --> A3{"🧪 Unit green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["📮 B · Follow-ups"]
        B1["🗂️ Grant creates register tasks"] --> B2["📞 One call to the agent"]
        B2 --> B3{"🧪 Integration and E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback (screenshots)?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

### Comments

- [x] A new line comment carries `kind: "blocker"` unless the switch says
      otherwise; an edit keeps or changes its kind.
- [x] Each saved comment shows the chip of its kind in Match, the review
      page and Tasks.

### Grant

- [x] Grant or Accept is disabled exactly while the card holds a blocker
      and reads `Grant (N blockers)`.
- [x] A bulk grant skips every card with a blocker.
- [x] A card with only feedback grants as today and posts the feedback.

### Follow-ups

- [x] A grant with follow-ups creates one register task per follow-up for
      the card's agent and sends that agent one radio call listing them.
- [x] A denied card creates no follow-up task.

### Tests

- Unit:
  - [x] mark kinds (default, edit), the grant gate and the bulk skip, with
        a negative control (the gate removed lets a blocked card grant).
- Integration:
  - [x] a hub grant with two follow-ups writes two register tasks and one
        call; a deny writes none.
- E2E:
  - [x] Chromium: comment a line, switch to Follow-up, Grant turns
        possible; switch back to Blocker, Grant turns grey; grant, the
        follow-up shows in Tasks.
