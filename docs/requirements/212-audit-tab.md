# 212 - Audit Tab

## User Story

As the operator, I want an Audit tab in the Stream that lists everything
the hub records in its database, tamper-evident, so that I can trace who
created, scored or decided what and when.

## Decisions (operator-confirmed 2026-12-04; do not re-litigate)

1. **One append-only store**: a new SQLite `audit.db` in the hub's state
   directory; every hub write (card created, decided, expired, score set,
   command run, rule set) appends one row: time, kind, actor, item id,
   payload. Rows are never updated or deleted. Rejected: only a viewer over
   the existing databases (no common log of the hub's own writes).
2. **Hash chain**: each row stores the SHA-256 of its payload and of the
   previous row's hash; a broken link is shown in the tab. Rejected: no
   chain (tampering invisible).
3. **Both places**: Stream → Audit shows the timeline, newest first,
   filters by kind and actor plus a search; a click opens the row's
   payload. Controls → Data shows one sub-tab per database (`audit.db`,
   `gates.db`, review store, security acceptances, aware store) as
   read-only tables, since Controls holds the configuration and storage
   views. Rejected: only the Stream (storage hidden among events), only
   Controls (the event flow belongs to the Stream).
4. **Scores of 211** are audit rows of kind `score.set`.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🗄️ A · Store"]
        A1["⛓️ audit.db, append on every hub write, chain check"] --> A2{"🧪 Unit and integration green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["📜 B · Tab"]
        B1["🗂️ Stream → Audit, filters, detail; Controls → Data"] --> B2{"🧪 E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback with screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Store

- [x] Every hub write path named in decision 1 appends exactly one row.
- [x] No code path updates or deletes an audit row.
- [x] Altering one stored row makes the chain check name that row.

### Tab

- [x] Stream shows an Audit tab: rows newest first, filter by kind and
      actor, search, click opens the payload.
- [x] A broken chain shows a warning on the first broken row.
- [ ] ~~Controls → Data lists one read-only sub-tab per database.~~
      superseded by 242 (operator pick 2026-12-09)

### Tests

- Unit:
  - [x] chain over fixed rows passes; an altered row is named.
- Integration:
  - [x] creating, scoring and deciding a decision appends three rows in
        order; the audit API pages them.
- E2E:
  - [x] Chromium: the tab lists the rows, filters, opens a payload, and
        flags a tampered row; Controls → Data shows the database sub-tabs.
