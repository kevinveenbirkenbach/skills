# 353 - Agent Dialog Cover Band

## User Story

As the operator, I want the agent dialog to open with a band in the agent's
belt colour, its avatar centred on the band's edge and its priority
changeable right there, so that the head reads at a glance like a Match card
and I change an agent's priority without leaving it.

## Decisions (operator-confirmed 2026-12-14; do not re-litigate)

1. **Cover band** (card 6eae7326): a band in the agent's belt colour (311)
   runs across the dialog's top, like the Match card head; the avatar sits
   centred on the band's lower edge, wholly inside the dialog. Rejected:
   Hero (a centred avatar without a band), Side profile (avatar left, one
   row of chips).
2. **Order below the avatar**: name with "♥ Alive · Day ▾" on one line;
   the subtitle "Agent · formerly …" with the birth date in small text;
   the priority row; the flow numbers as one thin strip (median flow time,
   flow efficiency, finished); the offices as chips with a "+N" chip for
   the rest; then the tabs.
3. **Actions in the band**: 🔔, 📣, 💬 and ✕ sit at the band's right end.
4. **Priority in the agent** (operator 2026-12-14): the priority row shows
   the rank in the agent order ("#3 of 14") with ▲ and ▼ and the priority
   profile as a menu; both change it, signed as on the Agent priority page
   (305).
5. **Avatar size**: large enough that each ring is a hover and right-click
   target of 359.
6. **Design standard**: follows 306; files `page-agent.js` and its
   stylesheet.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🛠️ A · Implementation"]
        A1["🎨 Band, avatar, rows, priority row"] --> A2{"🧪 Unit, integration, E2E green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Head

- [x] The agent dialog shows a band in the agent's belt colour across its
      top; the avatar's centre lies on the band's lower edge and no part of
      the avatar leaves the dialog's box.
- [x] Below the avatar, top to bottom: name with status and day, subtitle
      with former names and birth date, priority row, flow strip, office
      chips, tabs.
- [x] 🔔, 📣, 💬 and ✕ sit inside the band at its right end.
- [x] Offices that do not fit one line end in a "+N" chip whose tooltip
      lists the rest.

### Priority

- [x] ▲ moves the agent one rank up in the signed agent order and ▼ one
      down; the rank text shows the new rank once the passkey signed.
      Several steps ask the passkey once, 1.5 s after the last one, for the
      final order (owner 2026-12-29, issue 70); until then the row reads
      "#4 of 5 → #1, not signed".
      Proof: `tests/test_hub_agent_cover.py`
      `test_several_steps_ask_the_passkey_once_for_the_final_order_and_the_rank_turns_after_it`,
      `test_a_refused_passkey_leaves_the_signed_rank_and_the_next_step_starts_from_it`.
- [x] The profile menu lists every priority profile and Normal; a pick
      changes ring 1 of the avatar once signed.

### Tests

- Unit:
  - [x] The rank text and the "+N" overflow for 0, 1 and 5 hidden offices.
- Integration:
  - [x] A ▲ sent through the hub API changes the order the page reads.
- E2E:
  - [x] An opened agent dialog: band colour, avatar position, actions in
        the band, ▲ changes the rank.
