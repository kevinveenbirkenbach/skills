# 102 - Accounts without a Weekly Renewal

## User Story

As the operator, I want an account to carry only the weekly limit reset,
the resubscribe date and autorenew, so that no field asks for a weekly
renewal that does not exist.

## Decisions (operator-confirmed 2026-11-28; do not re-litigate)

1. **Renewal leaves**: the weekday and time field `renewal` leaves the
   store, `/api/accounts`, the Accounts panel, the export and the import.
   The subscription is described by `resubscribe` (the date it runs out)
   and `autorenew` (yes when it renews by itself); the weekday and time is
   the weekly limit `reset`. Rejected: keeping `renewal` as an optional
   field.
2. **Old data stays readable**: stored accounts lose their `renewal` key on
   the next read; the `renewal_day` and `renewal_time` columns of an import
   file are ignored, so exports made before this change still import.
3. **Build after the E2E run of 2026-11-28**, not before.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🗂️ A · Accounts"]
        A1["✂️ Drop renewal from store, API, panel, export, import"] --> A2{"🧪 Unit, integration and E2E green?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Store and API

- [x] `valid_account` in `orchestrator/kvb_orchestrator/accounts.py`
      accepts an account without `renewal` and refuses one that still
      sends it as an unknown key.
- [x] `GET /api/accounts` returns no `renewal` key, also for an account
      stored with one before the change.

### Import and export

- [x] The export header of `accounts_io.py` holds no `renewal_day` or
      `renewal_time` column.
- [x] Importing an export made before the change yields the same accounts
      without `renewal` and no error row.

### Panel

- [ ] The Accounts panel shows no Renewal column and its form no Renewal
      input.

### Tests

- Unit:
  - [x] `tests/test_hub_accounts.py`: validation without `renewal`, the
        dropped key on read.
- Integration:
  - [x] Export and import round trip of an old file in the accounts
        import tests.
- E2E:
  - [ ] The accounts E2E spec finds no Renewal column or input.
