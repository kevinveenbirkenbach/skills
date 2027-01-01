# 300 - Queue Card Motion

## User Story

As the operator, I want queue cards to arrive, run and leave with slow,
contained motion, so that the strip shows the flow of work without glows
spilling over edges or cards jumping.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Pulse stays inside**: the running pulse stays inside the card
   border. No glow overflows it, and its green never turns black at the
   edge.
2. **Leaving**: a finished card fades out slowly while sliding left; the
   whole row slides left to close the gap.
3. **Arriving**: a new card slides in slowly from the right while fading
   in its colour and contrast, the inverse of leaving.
4. **Relation**: applies the hub motion language (requirement 086) to the
   mini cards of requirement 299.
5. **Files**: `orchestrator/templates/queuetab.js`, `page-queue.js`,
   `style-ui.css`.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from the 2026-12-07 picks"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["💚 A · Running pulse"]
        A1["🫀 Pulse clipped to the card border, green to the edge"] --> A2{"🧪 E2E pixel check green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🎬 B · Leave and arrive"]
        B1["⬅️ Finished: fade out, slide left, row closes up"] --> B2["➡️ New: slide in from the right, fade in colour"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback (screen recording of the strip)?"}
        BF -- "✏️ changes" --> A1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install"]
```

## Acceptance Criteria

### Running pulse

- [x] A screenshot of a running card shows no pulse pixel outside the
      card's border box.
- [x] Along the inner border, the pulse's colour stays green: no sampled
      edge pixel is darker than the card's own green at its lowest pulse
      phase.

### Leaving

- [x] A finished card's opacity falls to 0 while its x position moves
      left; the cards to its right move left by its width plus gap.
- [x] During the leave no card changes its vertical position.

### Arriving

- [x] A new card starts right of its final slot at reduced opacity and
      saturation and reaches full opacity and saturation in its slot.

### Tests

- Unit: n/a: the motion is CSS and DOM order; logic stays in
  requirement 299's renderer.
- Integration: n/a: no server change.
- E2E:
  - [x] Chromium: run a fake job to finish, sample opacity and x of the
        leaving and neighbouring cards over the transition; add a job,
        sample the arriving card; pixel-check the running pulse edge;
        negative control: the same pixel check fails on today's glow
        (`tests/e2e/test_queue_motion_e2e.py`
        test_a_card_whose_job_finishes_fades_and_slides_left_and_the_next_card_closes_the_gap;
        `tests/e2e/test_queue_mini_e2e.py` for the arriving card and the
        pulse edge with its negative control).
