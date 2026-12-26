# 204 - Release Card States

## User Story

As the operator, I want every row of the release card and the Release
button to show at once whether it still waits for my key, is signed, runs
or is done, so that I never wonder or press Release twice.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Row chips**: each row shows one state chip: 🔑 waits for the key
   (amber), ✍️ signed (blue), ⏳ runs (light green), ✅ done exit 0
   (green), ❌ exit N (red); text and symbol, never colour alone.
2. **Button states**: 🔑 Release → 🔑… Waiting for the key (amber,
   disabled) → ⏳ Released (light green, disabled) → ✅ All released
   (green); a failed or refused signature returns it to Release with the
   reason. Rejected: the button state alone; a toast alone.
3. **Optimistic, then true**: the chip switches at the click and follows
   the hub's job state; the card never sends a second signature while one
   is pending.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔑 A · Release card"]
        A1["🏷️ Row chips and button states from the job state"] --> A2{"🧪 E2E green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Release card

- [x] After a click every accepted row shows 🔑 until the passkey answers.
- [x] After the signature every row shows ✍️, then ⏳, then ✅ or ❌ with
      its exit code from the hub's job.
- [x] The Release button is disabled from the click until all rows are
      settled or the signature failed; a second click sends nothing.
- [x] Each state carries a symbol and a text label (aria-label).

### Tests

- Unit:
  - n/a: page code, covered by E2E.
- Integration:
  - n/a: the hub's job state route is unchanged.
- E2E:
  - [x] `test_release_card_states_e2e.py`: a delayed fake passkey, the
        chips walk 🔑 → ✍️ → ⏳ → ✅ or ❌, the button stays disabled
        meanwhile, a double click sends one signature.
