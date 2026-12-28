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
   **Replaced by [484](484-the-hub-reads-the-use-of-each-account.md).**
2. **Used or remaining**: one `Used | Remaining` switch in the Accounts
   head, default Used, kept in the hub settings; the colour is the same in
   both modes. Rejected: a switch per account.
3. **Colour by pace** (replaces 069 decision 4): d = used percent minus the
   elapsed share of the reset week in percent; d ≤ -10 green, d = 0
   yellow, d = +10 orange, d ≥ +25 red, flowing in OKLCH between the
   stops. A tick on the bar marks the elapsed week share; the tooltip reads
   `used 42 %, week 35 %: 7 points ahead`. Rejected: the ratio of used to
   week share, which jumps in the first hours after a reset.
4. **Active account in blue**: the Accounts row of the account Claude Code
   is logged in with carries a blue highlight, beyond the marker of 028.
5. **Header chip**: a chip in the top bar shows the active account (short
   email) and its used share in the pace colour of decision 3; a click
   opens Resources at the Accounts panel. It joins the header chips that
   can be shown or hidden, like the rates of 014, and is off by default.
   Rejected: a chip that picks the account, since the hub cannot switch
   the login.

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

- [x] Dragging the slider of an account without a limit stores the share,
      and the bar shows it.
- [x] With tokens counted since the reset at the calibration, N further
      tokens grow the bar by N divided by the estimated limit.
- [x] With no tokens at the first calibration, a second one sets the
      estimate from the tokens between both.
- [x] An account with an explicit limit ignores the estimate.

### Mode

- [x] The switch flips the shown value and label between used and
      remaining and keeps the colour; a reload keeps the mode.

### Colour

- [x] d = -15 renders green, d = 0 yellow, d = +10 orange, d = +30 red,
      values between them interpolated.
- [x] The week tick sits at the elapsed share; the tooltip names used,
      week and the difference.

### Active account

- [x] The active account's row carries the blue highlight class; no
      other row does.
- [x] The header chip is hidden by default; switched on, it shows the
      active account and its used share in the pace colour, and a click
      opens the Accounts panel.

### Tests

- Unit:
  - [x] Limit estimate from one and from two calibrations; the pace
        colour stops (node and Python).
- Integration:
  - [x] `GET /api/accounts` carries the estimated limit after a
        calibration without one.
- E2E:
  - [x] An accounts spec drags the slider, flips the switch and checks
        the colour class and the tick, the blue active row and the header
        chip switched on.
