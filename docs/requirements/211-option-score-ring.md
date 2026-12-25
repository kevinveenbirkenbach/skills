# 211 - Option Score Ring

## User Story

As the operator, I want every option of a decision card, and every commit
card, to show one round traffic light with an overall percentage whose
sub-scores orbit it on hover, so that I can judge a choice at a glance and
inspect why it scored that way without reading the whole option.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Agent first, model only for gaps**: the agent sends each option's
   sub-scores with a one-sentence reason in `decision_request` (its own
   intuitive value, nearly no tokens). A missing sub-score the hub derives
   deterministically (the `kvb-check-score` values, the coverage delta of
   the latest CI run); only what neither gives goes to the smallest, fastest
   model at the lowest effort (Claude: Haiku, effort low; another runtime:
   its cheapest model). Rejected: the hub scoring every option itself
   (tokens and seconds per card); agent only (no second opinion).
2. **Metrics**: the `kvb-check-score` set (🎯 fix, 💥 break, 🛡️ security,
   💸 tokens, ⏱️ speed) plus 📉 coverage delta and ⚖️ legal, combined by the
   one `score.py` formula (SPOT with commit cards). 🎨 design, 🧭 UX and
   🏛️ architecture follow from the Quality repository's lenses: open until
   every bundle of this line has landed, then Quality is asked by radio
   call to deliver them soon; until then the ring shows what exists.
3. **Ring**: a circle with the overall percentage, its colour graded from
   red through yellow to green with the value. Rejected: one ring per
   category (crowds the option), a tooltip only (no inspection).
4. **Orbit**: hovering the ring shows each sub-score as a small coloured
   point orbiting the ring slowly; the points fade a few seconds after the
   pointer leaves. Clicking a point opens its detailed feedback (reason,
   source agent / CI / model) only when one exists; a point without feedback
   is not clickable. Rejected: a side drawer (context switch), a popover
   table (no orbit).
5. **Recorded**: every sub-score is written to the audit store of 212 with
   option, metric, value, source, reason and time.
6. **Scope**: decision options and commit cards (whose ring is drawn from
   their existing score block). Rejected: every card type (no data basis
   for ask, command and rule cards).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧮 A · Scores"]
        A1["📥 scores on decision_request, deterministic fill, model fill"] --> A2{"🧪 Unit and integration green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🚦 B · Ring and orbit"]
        B1["⭕ ring per option and commit card, 🪐 orbit, 🔍 detail"] --> B2{"🧪 E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback with screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> Q1["📻 After landing: radio call to Quality for 🎨 🧭 🏛️"]
    Q1 --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Scores

- [x] `decision_request` takes an optional `scores` per option: metric to
      `{value 0-100, reason}`; an unknown metric or a value outside 0-100
      is refused; without it nothing changes.
- [x] A metric the agent left out is filled from `score.py` or the CI
      coverage delta when available, else by one model call at the lowest
      tier; no model call runs when every metric is set. No CI run
      publishes a coverage delta yet, so coverage goes to the model until
      one does (robot decision 2026-12-11).
- [x] The overall value equals `score.py`'s formula over the same inputs.
- [x] Each sub-score lands in the 212 audit store with its source.

### Ring and orbit

- [x] Every decision option and every commit card shows the ring with its
      percentage; the colour at 0, 50 and 100 is red, yellow and green.
- [x] Hover shows one orbiting point per sub-score; they rotate and fade
      a few seconds after the pointer leaves; `prefers-reduced-motion`
      stops the rotation.
- [x] Clicking a point with a reason opens its detail; a point without one
      has no click target. Points and ring carry `aria-label`s.

### Quality

- [ ] After the line has landed, Quality received a radio call asking for
      the 🎨 design, 🧭 UX and 🏛️ architecture lenses.

### Tests

- Unit:
  - [x] the colour grade and the overall formula over fixed sub-scores.
- Integration:
  - [x] `decision_request` with scores stores, fills and refuses as above;
        the model fill is mocked and called only for a gap.
- E2E:
  - [x] Chromium: ring on an option, orbit on hover, fade after leave,
        detail on click of a point with a reason, none without.
