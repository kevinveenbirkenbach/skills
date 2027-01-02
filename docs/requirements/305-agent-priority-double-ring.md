# 305 - Agent Priority With a Double Ring

## User Story

As the operator, I want every agent's queue priority and mode to read from
its avatar alone, so that the Agent priority list stays one calm line per
agent and I see each agent's standing wherever its face shows.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **One line per agent**: avatar, then the name on one line with an
   ellipsis and the full name in the tooltip. No mode words, no segmented
   Absolute / Flexible / Normal buttons. Rejected: name with an emoji line
   below (two lines per agent), emoji at the row end (priority shown twice).
2. **Double ring**: the inner ring is the agent mode (free, mixed,
   guarded), the outer ring the queue priority. Absolute is a solid gold
   ring, Flexible a dashed blue ring, Normal no outer ring. Line style
   keeps it readable without colour. Rejected: colour only (colour-blind),
   a tiny emoji on the ring (busier).
3. **Every avatar**: one shared avatar-ring helper draws both rings on
   every avatar of the hub: Match card, deck strip, queue cards, radio,
   agent lists, bubbles, offices. Tiny avatars draw both rings 1 px thin.
   Rejected: only avatars from 20 px, only agent lists and Match.
4. **Switching**: on the Agent priority page a click on the avatar cycles
   Absolute → Flexible → Normal → Absolute; the passkey signs once, 1.5 s
   after the last click. On every other avatar a left click keeps opening
   the agent and the right-click menu offers the same cycle. Rejected:
   signing every click (two signatures from Absolute to Normal), a 3-emoji
   popover, the outer ring as a click target everywhere (slips).
5. **Third state is Normal**: no rule, the default; it shows no outer
   ring. Rejected: a new Gate state, renaming Normal to Gate.
6. **Header**: the title with an ⓘ tooltip holding today's explanation;
   the "N agents hidden" line goes (filter menu only, 298). Reorder by drag
   or Alt+↑/↓, no rank numbers (rank in the tooltip). Save and Reset are ✓
   and ↺ icons, shown only once the order changed. Rejected: keeping rank
   numbers, keeping the explanation paragraph.
   Save button as written: the agent priority order is signed only after an
   explicit click on Save; the automatic signing after a settle delay and
   its 10 second undo go. Until Save the changed order is visibly unsaved:
   the moved rows are dashed and ✓ and ↺ show. An unsaved order lives only
   in the open page: ↺, leaving the Agent priority view or reloading the
   page drops it unsigned, and the list shows the signed order again
   (operator pick 2026-12-09).
7. **Design standard**: follows 306.
8. **Files**: `orchestrator/templates/page-agent-order.js`,
   `page-queue.js` (`prioritySwitch`, `setAgentPriority`), the shared
   avatar-ring helper of 294, every avatar call site, `page-context.js`
   (right-click entry), their stylesheets.
9. **Ring per priority profile** (operator-confirmed 2026-12-10, card
   c7410147; profiles of 285 decision 9): the outer ring draws the
   profile's colour and line style. Line styles stay distinct across all
   profiles (solid, dashed, dotted, double), so the ring reads without
   colour (decision 2). The cycle of decision 4 walks every profile in
   their order, then Normal.
10. **Ring previews on the Profiles page** (decision 26110afb, operator
    pick "Page the sections" 2026-12-11): the profile ring previews of
    285 decision 11 sit on the Profiles page of the paged Tasks › Queue ›
    Controls (334 decision 14); the rings keep this requirement's helper
    and look.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["💍 A · Ring helper everywhere"]
        A1["🧩 Outer ring in the shared helper"] --> A2["🔁 Every avatar call site uses it"]
        A2 --> A3{"🧪 Unit + motion tests green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["📋 B · Agent priority list"]
        B1["🧩 One-line rows, ⓘ head, icon save"] --> B2["🔁 Cycle with one delayed signature"]
        B2 --> B3["🖱️ Right-click cycle elsewhere"]
        B3 --> B4{"🧪 Tests + 306 check green?"}
        B4 -- "🔴 no: fix" --> B1
        B4 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Rings

- [x] One helper draws both rings; `grep` finds no other avatar ring code
      in `orchestrator/templates`.
- [ ] ~~Absolute renders a solid gold outer ring, Flexible a dashed blue one,
      Normal none (computed style in a node probe).~~ superseded by 310
      decision 3 (priority is ring 1, Normal a white ring; operator pick
      2026-12-09)
- [ ] ~~The inner ring colour follows free, mixed and guarded.~~ superseded
      by 310 decision 4 (ring 2 is the isolation; operator pick 2026-12-09)
- [x] Every avatar call site (Match head, deck, queue card, radio row,
      agent list, bubble, office) renders through the helper.
- [x] The avatar tooltip names mode and priority.

### Agent priority list

- [x] Each row is one line: avatar and name; the name never wraps
      (`white-space: nowrap`, ellipsis) at 900 px width.
- [x] No visible Absolute, Flexible or Normal word in the list.
- [x] Three clicks within 1.5 s ask the passkey once and sign the final
      state only.
- [x] No rank number shows; the tooltip names the rank.
- [x] Save and Reset show only after a reorder; the order is taken over only
      after an explicit click on Save, never after a settle delay, and no
      10 second undo follows; until Save the moved rows are dashed, and ↺
      or leaving the Agent priority view drops the unsaved order
      (operator pick 2026-12-09; `tests/test_hub_agent_priority_cycle.py`).
- [x] The click on Save signs the order with the passkey, once at the end
      (owner 2026-12-29, issue 70). Without a signature over exactly that
      order the hub refuses it.
      Proof: `tests/test_hub_board.py`
      `test_the_order_of_the_agents_changes_only_with_one_signature_over_exactly_that_order`;
      `tests/test_hub_agent_priority_cycle.py`
      `test_save_asks_the_passkey_for_exactly_the_shown_order_and_hands_its_proof_over`,
      `test_a_refused_passkey_saves_nothing_and_the_order_stays_unsaved`.
- [x] Reloading the page drops an unsaved order and the list shows the saved
      order (operator pick 2026-12-09;
      `tests/e2e/test_agent_priority_cycle_e2e.py`, browser run only).
- [x] The explanation sits in the ⓘ tooltip; no "agents hidden" line.

### Elsewhere

- [x] A left click on an avatar outside the list opens the agent and
      changes no priority.
- [x] The right-click menu of an avatar offers the cycle with the same
      delayed signature.

### Profile rings (decision 9)

- [x] The priority ring (ring 1 since 310) takes the colour and line style
      of the agent's profile; two profiles never share both colour and line
      style (amended 2026-12-11: 285 decision 11 offers three line styles
      for any number of profiles, so the pair, not the style alone, is kept
      distinct; `queue.py priority profile set` and the drawer refuse a
      clash). The ring band keeps the flush 310 proportions, so the profile
      width does not change it.
- [x] The avatar cycle walks every profile in order, then Normal, with the
      same delayed single signature.
- [ ] Decision 10 (26110afb): the ring previews show on the Profiles page
      of Tasks › Queue › Controls without an inner scroll at 1920, 1366,
      900 and 390 px.

### Tests

- **Unit**: node probes for the helper (three outer states, three inner
  states, tooltip), the delayed single signature (fake clock: 3 clicks,
  one signature; a click after 1.5 s starts a new one), the one-line row
  and the hidden save buttons; negative controls for each.
- **Integration**: the signed priority argv reaches `queue.py priority`
  as before (existing queue priority tests stay green).
- **E2E**: the Agent priority page at 900 px shows no wrapped name and no
  overflow (306 check); a right-click cycle on a Match head avatar signs
  once.
