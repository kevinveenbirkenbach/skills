# 143 - Accounts Highlighting

## User Story

As the operator, I want the Accounts table to show which account is active
and which still have budget, so that I pick the right account at a glance.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **Auto plus manual pin**: the active account is the one Claude Code is
   signed in with on this computer. The newer of two signs names it: the
   start of a session (SessionStart hook), or the look that
   [484](484-the-hub-reads-the-use-of-each-account.md) takes every minute. A
   pin in a row overrides it until it is unpinned or Claude Code signs in
   with another account. Rejected: auto only; manual only. The look and the
   end of the pin by a sign-in were ordered by the operator on 31 December
   2026.
2. **Tint by remaining**: the whole row is tinted green with more than
   50 % left, amber with 10 to 50 %, no tint below 10 % or when exhausted;
   the active row also gets a bold left border.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🎨 A · Rows"]
        A1["📌 Active: hook plus pin"] --> A2["🟩 Tint by remaining budget"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Active

- [x] Without a pin, the row of the account Claude Code is signed in with
      has the bold left border.
- [x] A pinned row has the border instead, signed and stored in the hub,
      until it is unpinned or the next criterion ends the pin.
- [x] A sign-in with another account moves the border within three minutes,
      also while a session runs, and ends the pin; signing in with the
      account of before does not bring the pin back. Being signed out ends
      no pin. A pin stored before 31 December 2026 names no sign-in and
      ends once, at the update.

### Budget

- [x] Rows with more than 50 % left are green, 10 to 50 % amber, below
      10 % or exhausted untinted; the tint follows the Used/Remaining
      numbers already shown.

### Tests

- Unit:
  - [x] Active resolution (hook, pin, unpin), tint thresholds at 9.9, 10,
        50 and 50.1 %, negative control with the pin ignored.
- Integration:
  - [x] The pin is stored and served in the accounts view.
- E2E:
  - [x] Tints and border at 1920 and 390, pin and unpin.
