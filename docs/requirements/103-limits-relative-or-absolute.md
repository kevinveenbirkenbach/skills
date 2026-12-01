# 103 - Limits Relative or Absolute per Value

## User Story

As the operator, I want each limit level to be set in percent or in an
absolute unit, so that a big disk does not stop jobs while hundreds of GB
are still free.

## Decisions (operator-confirmed 2026-11-28; do not re-litigate)

1. **A switch per value**: each of the four levels (lower, upper, stop,
   mayday) of cpu, ram, swap and disk carries its own unit switch between
   percent and absolute; psi stays percent, it has no absolute unit.
   Rejected: one switch per metric; disk only.
2. **Absolute units**: disk, ram and swap in GB free, so the order flips
   (a lower level means more GB free); cpu in busy cores. Rejected: GB
   used.
3. **Stored form**: `limits.json` stores a level as `{value, unit}`; a bare
   number stays percent, so today's file keeps working unchanged.
4. **One order check**: `limits.py` converts every level to percent of the
   current total before it checks lower < upper < stop < mayday.
5. **Limits board**: the board of 084 and the chart drag of 091 show and
   edit both units, the switch per value; an edit still needs the passkey.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["⚖️ A · Limits"]
        A1["🔢 Unit per level in limits.py and watch.py"] --> A2{"🧪 Unit tests green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🎚️ B · Board"]
        B1["🔀 Unit switch on the Limits board and chart"] --> B2{"🧪 Integration and E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Limits

- [x] `skills/kvb-org-organize/scripts/limits.py` loads a file mixing
      percent and absolute levels and refuses one whose levels, converted
      to percent, break lower < upper < stop < mayday.
- [x] A `limits.json` of bare percent numbers loads with the same levels
      as before the change.
- [x] `watch.py admit` with disk `stop: {value: 20, unit: "GB"}` admits at
      25 GB free and refuses at 15 GB free.
- [x] A psi level with an absolute unit is refused.

### Board

- [ ] Each level on the Limits board shows a unit switch; switching it
      converts the shown value at the current total and saves `{value,
      unit}` after the passkey.
- [ ] Dragging a limit line on the chart keeps the level's unit.

### Tests

- Unit:
  - [x] Mixed units, flipped order, bare numbers and the psi refusal in
        the limits tests; the GB-free admission in `tests/test_watch.py`.
- Integration:
  - [x] The limits API round trip of a level switched to GB and back.
- E2E:
  - [ ] `tests/e2e/test_resource_limits_e2e.py` switches a disk level to
        GB, saves it and finds it after a reload.
