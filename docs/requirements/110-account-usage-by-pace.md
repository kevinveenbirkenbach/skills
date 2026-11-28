# 110 - Account Usage by Pace

## User Story

As the operator, I want to set how much of an account is used even
without a token limit, switch between used and remaining, and see by
colour whether I am ahead of or behind the week, so that I know which
account I can still spend.

## Decisions (operator-confirmed 2026-11-28; do not re-litigate)

1. **Calibrate without a limit** (amends 069 decision 1): the slider works
   on every account. Setting x % at time t stores `{share, at}` as today;
   without an explicit limit the hub estimates it as the tokens counted
   since the reset at t divided by x. When that count is zero, the bar
   stays at x until a second calibration, and then the limit is the tokens
   counted between both calibrations divided by the difference of their
   shares. From the estimate on, the bar counts on. An explicit limit
   still wins. Rejected: a manual value without counting on.
2. **Used or remaining**: one `Used | Remaining` switch in the Accounts
   head, default Used, kept in the hub settings; the colour is the same in
   both modes. Rejected: a switch per account.
3. **Colour by pace** (replaces 069 decision 4): d = used percent minus the
   elapsed share of the reset week in percent; d ≤ -10 green, d = 0
   yellow, d = +10 orange, d ≥ +25 red, flowing in OKLCH between the
   stops. A tick on the bar marks the elapsed week share; the tooltip reads
   `used 42 %, week 35 %: 7 points ahead`. Rejected: the ratio of used to
   week share, which jumps in the first hours after a reset.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📊 A · Usage by pace"]
        A1["🎚️ Calibration without a limit"] --> A2["🔁 Used and remaining switch"]
        A2 --> A3["🌈 Pace colour and week tick"]
        A3 --> A4{"🧪 Unit, integration and E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Calibration

- [ ] Dragging the slider of an account without a limit stores the share,
      and the bar shows it.
- [ ] With tokens counted since the reset at the calibration, N further
      tokens grow the bar by N divided by the estimated limit.
- [ ] With no tokens at the first calibration, a second one sets the
      estimate from the tokens between both.
- [ ] An account with an explicit limit ignores the estimate.

### Mode

- [ ] The switch flips the shown value and label between used and
      remaining and keeps the colour; a reload keeps the mode.

### Colour

- [ ] d = -15 renders green, d = 0 yellow, d = +10 orange, d = +30 red,
      values between them interpolated.
- [ ] The week tick sits at the elapsed share; the tooltip names used,
      week and the difference.

### Tests

- Unit:
  - [ ] Limit estimate from one and from two calibrations; the pace
        colour stops (node and Python).
- Integration:
  - [ ] `GET /api/accounts` carries the estimated limit after a
        calibration without one.
- E2E:
  - [ ] An accounts spec drags the slider, flips the switch and checks
        the colour class and the tick.
