# 274 - Recycle Button Shows Storage Pressure Calmly

## User Story

As the operator, I want the dock's recycle button to look like every other
dock icon while storage is fine, turn orange when it matters and slide into a
slow red pulse only when it gets dangerous, so that it never nags without
reason and I notice real danger.

## Decisions (operator-confirmed 2026-12-07; do not re-litigate)

1. **Origin**: operator screenshot 2026-12-07: the button carries a coloured
   ring and pulses while nothing is urgent; the animation does not look good.
2. **Trigger is storage pressure**: the level comes from disk, RAM and swap
   use against their bands in `limits.json`, the worst of the three wins.
   Item risk in the cleanup plan no longer colours the button; it stays in
   the sheet. Rejected: item risk alone, item risk and disk combined.
3. **Three looks**:
   - below each source's `upper`: neutral, the same colour as the other dock
     icons, no ring, no animation;
   - from `upper` to `stop`: orange icon, static;
   - from `stop` to `mayday`: the colour slides from orange to red with the
     distance to `mayday`, and only here a calm pulse (opacity 0.55 to 1,
     about 2.5 s, no scaling); at `mayday` and above full red.
   Rejected: a coloured badge, a coloured ring.
4. **Tooltip**: names the deciding source and its value, for example
   `Swap 87 % (stop 85 %)`, and what a click opens.
5. **Reduced motion**: `.calm` and `prefers-reduced-motion` stop the pulse;
   the colour stays.
6. **Order**: hub line, right after 273.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Requirement from operator screenshot"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["♻️ A · Button"]
        A1["📊 Level from disk, RAM, swap against limits.json"] --> A2["🎨 Neutral, orange, orange-to-red"]
        A2 --> A3["💓 Calm pulse only from stop on"]
        A3 --> A4{"🧪 Unit + E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Level

- [x] Disk 60 %, RAM 70 %, swap 50 % (all below `upper`) give `neutral`.
- [x] RAM 87 % with the others below `upper` gives `relevant`.
- [x] Swap 87 % (between `stop` 85 and `mayday` 90) gives `danger` with a
      red share of 0.4.
- [x] A missing source counts as below `upper`; a missing `limits.json`
      gives `neutral`.

### Look

- [x] `neutral`: the button's computed colour equals the settings button's,
      no ring, no animation.
- [x] `relevant`: orange, no animation.
- [x] `danger`: colour between orange and red by the red share, a pulse of
      about 2.5 s without `transform`; `.calm` stops it.
- [x] The tooltip names the deciding source, its value and its band.

### Tests

- Unit:
  - [x] the level rule for the cases above; negative control: today's rule
        (item risk) gives a ring for a plan with only low items.
- Integration:
  - [x] the hub's state carries the storage level from a fixture
        `limits.json` and fixture host readings.
- E2E:
  - [x] Chromium at 1366 and 390 px with the three levels forced; computed
        colour and animation asserted; screenshots.
