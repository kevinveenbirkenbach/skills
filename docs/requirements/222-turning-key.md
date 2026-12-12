# 222 - Turning Key

## User Story

As the operator, I want the release card to show a turning key instead of
the words "Waiting for the key", so that the state reads at a glance without
text.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **Button and rows** (operator pick): while the passkey is pending, the
   Release button and every row chip show only the key icon, turning slowly
   like a key in a lock; the tooltip says "Waiting for your passkey".
   Rejected: button only, a pulse.
2. **Reduced motion**: with `prefers-reduced-motion` the key pulses softly
   instead of turning.
3. The other states of 204 stay; the aria-label keeps the words.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔑 A · Key"]
        A1["🔑 Icon-only key state, turn animation"] --> A2{"🧪 Unit and E2E green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

- [x] In the key state the Release button and the row chips show no visible
      text, only the turning key; the tooltip and aria-label say "Waiting for
      your passkey" (`releasestates.js` ROWS.key iconOnly, buttonState;
      `page-match.js` matchAct turning, releaseCard, releaseChip;
      `style-match.css` .turning-key; `tests/test_hub_turning_key.py` with a
      negative control).
- [x] With reduced motion the key pulses instead of turning
      (`style-match.css` turning-key-pulse under `prefers-reduced-motion`;
      `tests/e2e/test_turning_key_e2e.py`; runs after the install).

### Tests

- Unit:
  - [x] `releasestates.js` key state: icon only, label kept for aria, with a
        negative control (no other state is icon only, the other chips keep
        their words) (`tests/test_hub_turning_key.py`,
        `tests/test_release_states.py`).
- Integration:
  - n/a: page only.
- E2E:
  - [x] Chromium: during the key state the button has no visible text and a
        running animation; with emulated reduced motion the pulse runs
        (`tests/e2e/test_turning_key_e2e.py`; runs after the install).
