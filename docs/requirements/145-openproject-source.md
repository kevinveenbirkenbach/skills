# 145 - OpenProject Source

## User Story

As the operator, I want OpenProject work packages in the hub's boards and
Gantt charts, with filters from OpenProject's own fields, so that people's
work and agents' work share one place.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **Host client**: a host timer reads OpenProject (Community edition API
   v3) like the GitHub sampler; the API token lives in the operator's
   keyring (`secret-tool`), never in the hub. Rejected: a token file.
2. **Discovery menu**: a menu lists the instance's projects and boards; the
   operator ticks which to include, stored in the host config.
3. **Generated fields and filters**: the client reads OpenProject's field
   schema (including custom fields) and the hub builds filter keys from it
   through a filter registry; deterministic code, no AI at run time.
4. **Mapping**: work package status maps onto the shared board columns by a
   generated, editable table; start and due dates feed the Gantt chart.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📥 A · Read"]
        A1["🔑 Host client, keyring token"] --> A2["🗺️ Discovery and status mapping"]
        A2 --> A3{"🧪 Unit and integration green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🗂️ B · Show"]
        B1["🧩 Work packages on boards and Gantt"] --> B2["🔎 Filters from the field schema"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Read

- [x] With a token in the keyring and two ticked projects, their work
      packages appear in the hub within one timer run.
- [x] No token, URL secret or password reaches the hub's state, settings
      or page.
- [x] An unreachable instance yields a stored error shown in the source
      list, retried on the next run.

### Show

- [x] Work packages show on the board in the column their status maps to
      and on the Gantt chart with start and due dates.
- [x] Every OpenProject field, custom fields included, is a filter key
      (`op.<field>:`) with its values offered in the filter menu.

### Tests

- Unit:
  - [x] Schema to filter keys, status mapping, work package to row,
        negative control with a custom field dropped.
- Integration:
  - [x] A stubbed OpenProject API through the host client into the hub.
- E2E:
  - [ ] Seeded work packages on board, Gantt and filter at 1920 and 390.
