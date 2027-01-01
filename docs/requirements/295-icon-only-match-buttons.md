# 295 - Icon-Only Match Buttons

## User Story

As the operator, I want the Match buttons as plain icons whose meaning a
tooltip gives, with Accept showing a running figure while the card's job
runs, so that the card stays calm and I still see that its work is in
progress without losing the Accept button.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Icon-only buttons**: every Match action button shows only its icon;
   its name and key come from the quiet tooltip (requirement 291).
2. **Slow crossfade ✓ ↔ runner**: while a job of the shown card runs,
   Accept is never replaced. It keeps its green round shape, stays
   clickable, and its icon crossfades every 3 s between ✓ and a running
   figure. With no job running it shows ✓ only.
   - Rejected: a runner dot in the button corner; a pulsing ring.
3. **Release beside running rows** (bug, fixed): new decisions re-enable
   Release while rows run; only a pending passkey disables it. This
   requirement keeps it as a regression criterion.
4. **Files**: `orchestrator/templates/page-match.js`, `idledeck.js`,
   `style-match.css`.
5. **Superseded by 393** (operator 2026-12-17): while a job runs, Accept
   no longer crossfades ✓ and the runner. It steps between a standing and
   a walking person, about 0.7 s per pose, without ✓; decision 2 holds
   only for the shape and the click. See
   [393](393-match-detail-view-and-head-bar.md).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from the 2026-12-07 picks"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔘 A · Buttons"]
        A1["🔣 Icons only, tooltip names action and key"] --> A2["🏃 Accept crossfades ✓ ↔ runner every 3 s while a job runs"]
        A2 --> A3["🔓 Release enabled unless a passkey is pending"]
        A3 --> A4{"🧪 Unit + E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback (button screenshots, idle and running)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### Icons

- [x] No Match action button renders visible text; each has a tooltip
      naming its action and key.

### Running state

- [x] With a job of the shown card running, Accept keeps its green round
      shape and its click accepts the card.
- [ ] ~~Its icon alternates between ✓ and the running figure with a 3 s
      period (±0.3 s), as a crossfade (both icons partly visible during
      the change).~~ superseded by 393 decision 6 (Accept steps between a
      standing and a walking person, without ✓)
- [x] When the job ends, the icon settles on ✓ within one poll cycle.
- [x] A card without a running job shows ✓ only.

### Release

- [x] With rows running and a new decision made, Release is enabled.
- [x] With a passkey prompt pending, Release is disabled and its tooltip
      names the pending passkey.

### Tests

- Unit:
  - [x] button state from (job running, passkey pending) for all four
        combinations;
  - [x] negative control: running job with Accept replaced by another
        element fails the shape check.
- Integration:
  - [x] fake hub with one running row: the card API marks the shown card
        as running, Release is offered.
- E2E:
  - [x] Chromium (`tests/e2e/test_idle_deck_pause_e2e.py`,
        `tests/e2e/test_match_release_e2e.py`): sample the Accept icon
        over 7 s, click Accept mid-fade, check Release beside a running
        row.
        Proof: `tests/e2e/test_idle_deck_pause_e2e.py`,
        `test_chromium_a_running_card_keeps_round_accept_which_steps_between_a_walking_and_a_standing_person`:
        samples the icon until eight steps, clicks Accept while it steps and
        finds Release enabled while the three jobs run; the look of the icon is
        393 decision 6. `tests/e2e/test_match_release_e2e.py`,
        `test_chromium_release_stays_open_for_a_new_decision_beside_a_released_row_that_still_runs`:
        a released row runs, and Release takes the next decision.
