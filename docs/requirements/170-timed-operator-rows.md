# 170 - Timed Operator Rows

## User Story

As the operator, I want an agent to queue a row that only opens at a time
or once a condition holds, so that I see it waiting in the deck instead of
the agent dropping it and setting itself a reminder.

## Decisions (operator-confirmed 2026-12-02; do not re-litigate)

1. **Gates**: `operator.py add` takes any of four release gates, all of
   which must open before the row is released:
   - `--not-before <UTC time>` or `--in <duration>`: a clock;
   - `--after-check <kind:arg>`: a done-test reusing the check kinds
     `pushed`, `installed`, `binary` and `absent`;
   - `--after <task>`: another operator row is done;
   - `--not-after <UTC time>`: an expiry window; once past, the card says
     "Window missed" and needs a new row.
2. **Stamp**: a waiting card is greyed like the 160 CLI rows and says
   "Waits until 10:08", "Waits for <check>" or "Waits for <task>".
   Rejected: "Scheduled", "Not before", "Embargo".
3. **Countdown**: a clock gate shows the time in local time with the
   relative rest ("10:08 · in 42 min") and a read-only analog dial running
   down to the release (`dial({readonly: true, live})` of 087).
   Rejected: time only; a progress ring.
4. **Release**: the open gate turns the card into a normal row and sends a
   radio post plus a desktop notification "row released"; it never runs on
   its own. Rejected: silent release; auto-run of a pre-signed row.
5. **One mechanism**: waiting is a new `row_blocked_kind` "waiting" beside
   running, queued, terminal and unrunnable; `operator.py run` refuses a
   waiting row with the same words. Rejected: a scheduler daemon; agents'
   own cron reminders.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["⏳ A · Gates in operator.py"]
        A1["🧩 --not-before, --in, --after-check, --after, --not-after; run refuses"] --> A2{"🧪 Unit green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🕰️ B · Hub card"]
        B1["🧩 waiting kind, stamp, dial countdown, release notice"] --> B2{"🧪 Unit and E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback with screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Gates

- [x] `operator.py add --not-before 2026-12-02T10:08Z ...` stores the gate;
      `operator.py run` before 10:08 exits non-zero naming "Waits until".
- [x] `--in 1h` stores now plus one hour as `not_before`.
- [x] `--after-check installed:<path>` keeps the row waiting until that check
      passes; an unknown kind is refused at `add`.
- [x] `--after <task>` keeps the row waiting until that task is done; an
      unknown task is refused at `add`.
- [x] `--not-after` in the past marks the row "Window missed" and `run`
      refuses it.

### Hub

- [x] A waiting row's card is greyed and carries the stamp of decision 2.
- [x] A clock gate shows "HH:MM · in N min" and a read-only dial whose hand
      reaches 0 at the release.
- [x] At release, which the hub's `operator.py release` pass finds within
      RELEASE_SECONDS (60 s), the card ungreys and one radio post to
      Operator and the adders goes out, once; the page's desktop notice for
      radio to Operator shows it.

### Tests

- Unit:
  - [x] `test_operator.py`: each gate stored, refused when malformed, and
        `run` refusing a waiting or missed row.
  - [x] `test_hub_state.py` or a new `test_hub_waiting_rows.py`: kind
        "waiting", the stamp per gate, the release transition, one notice.
- Integration:
  - [x] The hub's operator rows route returns `waiting` and the stamp for a
        clock-gated row and a normal row after the clock passes.
- E2E:
  - [x] `test_waiting_row_e2e.py`: the greyed card with the stamp and the
        dial, then the ungreyed card after a faked clock passes the gate.
