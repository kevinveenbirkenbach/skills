# 351 - Review Runs in Plain Sight

## User Story

As the operator, I want every push review an agent waits on to show its
state on the Match card, in the Queue tab and in the harbour, so that I see
which review runs, which waits and why without reading the radio.

## Decisions (operator-confirmed 2026-12-13; do not re-litigate)

1. **Origin**: operator SECURITY radio 2026-12-13 20:58 (msg
   0571b166fab96262) asked how review requests on Match cards, in the busy
   pictures and elsewhere become transparent. Pick "Same, plus harbour now"
   (decision 01d31068765d87ab, msg 16ada1b78c47fa45). Rejected: card strip
   only (it cannot show the FIFO place or the wait reason, and the stalls
   stay); review at commit time (a workflow change, not visibility); review
   runs as first-class objects with reorder and waive on every surface (the
   same value in phases, at more risk).
2. **Name**: a *review run* is one `review.py run` of an agent; the word
   *review* alone stays with the hub's existing review cards.
3. **One source**: a review run is the queue job of kind `review` that
   requirement 337 introduces. It carries agent, repository, range, changed
   files, tier and, per lens, state (waiting, running, clean, findings,
   skipped), minutes, booked and peak RAM, plus its FIFO place and wait
   reason. The hub state carries them as `review_runs`, and `/api/harbour`
   reads the same list (SPOT).
4. **Card strip**: a push, PR or merge Match card whose head equals a review
   run's head shows one row per lens (icon, state, minutes), booked against
   peak RAM, and a wait chip with the reason and the FIFO place. A stamped
   run shows its verdict and stamp time instead.
5. **Reviews group**: the Queue tab lists review runs as one group above the
   other jobs, sorted by FIFO place: place, agent, repository, files, tier,
   state, RAM booked/peak, reason.
6. **Harbour now**: waiting review runs stand as crates with their FIFO
   number in front of the `inspection-shed` station; running ones sit inside
   with one lamp per lens (grey waiting, amber running, green clean, red
   findings); a stamped crate gets the wax seal and moves to its
   repository's gangway; the agent's figure shows "waits on review #N". New
   art follows style C of `.state/harbour-art/STYLE.md`.
7. **Scope**: admission, slots and RAM booking of the review kind belong to
   requirement 337; this requirement only shows them.
8. **As built**: a run keeps its lenses in `review.sqlite3` and its queue
   entry names it (`held-<mode> --run <id>`), so the hub reads both without a
   call per poll. The queue books one hold per run, so booked and peak RAM
   stand on the run and not on each lens; the peak is empty until the queue
   measured it. The FIFO place counts every waiting job of the queue, as the
   Queue tab does. The lenses are the script lenses `review.py run` starts;
   a judging lens is an agent's own work and holds no queue job.
   No new picture was drawn: the Harbour composes these crates from the
   crate of the crane queue and signs it paints, each with a glyph beside
   its colour. A pier keeps the four newest sealed crates; an ended run
   without a stamp stays in the shed while there is room.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement written"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧾 A · One source"]
        A1["🔗 Queue review jobs + lens holds + stamps → review_runs"] --> A2{"🧪 Unit + negative controls green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🃏 B · Card strip and Reviews group"]
        B1["🪪 Lens strip + wait chip on push, PR, merge cards"] --> B2["📋 Reviews group in the Queue tab"]
        B2 --> B3{"🧪 JS unit + targeted e2e green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> C1
    subgraph C["⚓ C · Harbour"]
        C1["📦 Crates at the inspection shed, lamps per lens, wax seal"] --> C2["🧍 Agent figure: waits on review #N"]
        C2 --> C3{"🧪 Model tests + targeted e2e green?"}
        C3 -- "🔴 no: fix" --> C1
        C3 -- "🟢 yes" --> CF{"💬 Operator feedback on screenshots?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### One source

- [x] With a fake queue holding one running and one waiting `review` job, the hub state's `review_runs` lists both with every field of decision 3 (unit) (`tests/test_hub_review_runs.py`).
- [x] A lens hold started inside a running review run changes that lens to `running` within one poll and to `clean` or `findings` when it ends (unit) (`tests/test_code_review_progress.py`).
- [x] A run whose stamp lands in `review.sqlite3` shows its verdict and stamp time (unit) (`tests/test_hub_review_runs.py`).
- [x] `/api/harbour` returns the same `review_runs` entries as the hub state (unit comparing both) (`tests/test_hub_review_runs.py`).

### Card strip and Reviews group

- [x] A push card whose head equals a running run's head renders one row per lens with state and minutes (JS unit with a fixture) (`tests/test_hub_review_runs_page.py`).
- [x] A waiting run renders the wait chip with its reason and FIFO place (JS unit) (`tests/test_hub_review_runs_page.py`).
- [x] A card without a matching run renders no strip (JS unit; negative control for the matcher) (`tests/test_hub_review_runs_page.py`).
- [x] The Queue tab renders a Reviews group above the other jobs, sorted by FIFO place, with the columns of decision 5 (JS unit) (`tests/test_hub_review_runs_page.py`).

### Harbour

- [x] The harbour model places each waiting run as a crate with its FIFO number at the `inspection-shed` station (JS unit) (`tests/test_hub_harbour_review.py`).
- [x] A running run gets one lamp per lens in the colour of its state (JS unit) (`tests/test_hub_harbour_review.py`).
- [x] A stamped run's crate carries the seal and moves to its repository's gangway (JS unit) (`tests/test_hub_harbour_review.py`).
- [x] The figure of an agent with a waiting run shows "waits on review #N" (JS unit) (`tests/test_hub_harbour_review.py`).

### Tests

- Unit: every criterion above, each with a negative control that fails without the change.
- Integration: one fake queue with two review runs feeds the hub state and `/api/harbour`; the card, Queue tab and harbour models read identical entries.
- E2E: one targeted Playwright spec loads the hub with the fake runs and finds the strip on the card, the group in the Queue tab and the crate at the shed; the full suite runs in CI only.
