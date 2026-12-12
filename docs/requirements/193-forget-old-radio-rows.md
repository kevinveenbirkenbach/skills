# 193 - Forget Old Radio Rows

## User Story

As the operator, I want radio rows older than a set age to leave the
read-aloud and bubble queue unspoken, so that the queue never piles up and
the hub speaks what is current.

## Decisions (operator-confirmed 2026-12-03; do not re-litigate)

1. **Default**: rows older than 10 minutes are forgotten.
2. **Setting**: hub setting `forget`, whole seconds from 60 to 3600, set on
   the known analog clock (`dial()`), 1 to 60 minutes.
3. **Place**: a clock button next to "Read radio aloud" in Notifications →
   Notification channels; its tooltip explains it
   ([symbols over text](../design-rules.md#symbols-over-text)).
4. **Both queues**: the speech queue is pruned when a row arrives and again
   before each item plays; waiting silent bubbles are pruned on each poll.
5. **Clock**: ages count against `state.now`, the poll's server time, the
   same clock the arrival check uses.

## Approach

```mermaid
flowchart TD
    subgraph A["🛠️ A · Implementation"]
        A1["⚙️ settings.forget (600 s)"] --> A2["🧹 Voice.fresh prunes speech and bubble queues"]
        A2 --> A3["⏱️ Clock button + dial sheet"]
        A3 --> A4{"🧪 Unit tests green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> AF{"💬 Operator feedback?"}
    AF -- "✏️ changes" --> A1
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

### Setting

- [x] `settings.SETTINGS["forget"] == 600`; 59, 3601, floats, booleans and strings get 400 (`test_hub_settings.py`).
- [x] A settings sheet without `forget` keeps the saved value.

### Queues

- [x] `Voice.fresh` drops items whose row or own `ts` is older than `forget`, keeps undated ones (`test_hub_voice.py`).
- [x] `speakRows` admits only rows younger than `forget`; `pump` prunes before it plays.

### UI

- [x] The clock button shows the age in minutes and opens the dial sheet; Save stores `forget` (E2E).

### Tests

- [x] Unit: setting bounds, `Voice.fresh`, the speech and bubble probes.
- [x] Integration: n/a: covered by the settings route test.
- [ ] E2E: set 1 min on the clock, queue an old row: it is neither spoken nor shown.
