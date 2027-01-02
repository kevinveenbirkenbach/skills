# 359 - Interactive Rings in the Agent Dialog

## User Story

As the operator, I want each ring of the avatar in the agent dialog to
explain itself on hover and to offer its own menu on right-click, so that I
understand where the agent stands and change its priority or belt right
there.

## Decisions (operator-confirmed 2026-12-14; do not re-litigate)

1. **A tooltip per ring** (operator 2026-12-14): hovering ring 1, 2 or 3 of
   the agent dialog's avatar shows what the ring means, its value and
   where the agent stands:
   - ring 1, priority: profile and rank, e.g. "Priority Absolute, profile
     1 of 3 · rank 3 of 14";
   - ring 2, isolation: the level and the next one up, e.g. "Isolation
     orange: sandbox (bubblewrap); yellow needs an own VM or container";
   - ring 3, belt: belt, place in its pool and the points to the next
     belt, e.g. "Belt Brown, 7 of 9 · top 18 % of 14 agents · 1120
     points, Red from 1400".
2. **A menu per ring** (card 821ff693): right-click on ring 1 offers the
   profiles plus Normal and one rank up or down in the agent order, signed
   as today (305); on ring 3 it sets or clears the passkey-signed belt
   field of the principal sheet (311 decision 8); on ring 2 it opens a
   read-only menu with the measured state and what would raise it, since
   isolation reflects how the agent runs. Rejected: priority ring only,
   one menu for the whole avatar.
3. **Only in the agent dialog**: the dialog's large avatar; every smaller
   avatar keeps today's right-click menu (305 decision 4).
4. **Hit area**: each ring's hover and right-click area is its own drawn
   band.
5. **Files**: `avatarrings.js`, `page-agent.js`, `page-context.js` and
   their stylesheets.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛠️ A · Implementation"]
        A1["💬 Ring tooltips"] --> A2["🖱️ Ring menus"]
        A2 --> A3{"🧪 Unit, integration, E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Tooltips

- [x] Hovering ring 1, 2 and 3 in the agent dialog shows the matching
      tooltip with meaning, value and standing as in decision 1.
- [x] A ring with an overridden belt says so in its tooltip.

### Menus

- [x] Right-click on ring 1 lists the profiles, Normal, "Rank up" and
      "Rank down"; a picked profile changes the ring once signed.
- [x] "Rank up" and "Rank down" change the rank once the passkey signed,
      one signature for the final order as for ▲ and ▼ of 353 (owner
      2026-12-29, issue 70).
      Proof: `tests/test_hub_agent_cover.py`
      `test_several_steps_ask_the_passkey_once_for_the_final_order_and_the_rank_turns_after_it`;
      the menu calls the same `agentRankStep()`.
- [x] Right-click on ring 3 sets or clears the belt override through the
      signed belt field; ring 3 then shows the overridden belt.
- [x] Right-click on ring 2 shows the measured isolation and the next
      level up, with no changing entry.
- [x] A right-click on an avatar outside the agent dialog opens the same
      menu as before this change.

### Tests

- Unit:
  - [x] Tooltip text per ring from fixture priority, isolation and belt
        data; which ring a point of the avatar hits.
- Integration:
  - [x] A belt override sent through the hub API is what ring 3 reads
        back.
- E2E:
  - [x] In the agent dialog: three tooltips, the ring 1 menu changes the
        profile, the ring 3 menu sets and clears an override, ring 2 has
        no changing entry.
