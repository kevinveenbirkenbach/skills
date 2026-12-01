# 128 - Filter Syntax, Agent Filter and Bookmarks

## User Story

As the operator, I want to filter tasks by agent and by any combination of
fields, typed or picked, and to save and share those filters, so that I
reach the view I need in one step.

## Decisions (operator-confirmed 2026-11-29; do not re-litigate)

1. **GitHub-style syntax** in the search field: plain words stay free
   text; tokens `key:value`, a comma is OR (`agent:Main,Stage`), several
   tokens are AND, a leading minus is NOT (`-kind:queue`), and `( … OR … )`
   groups the rare complex case. Keys: agent, status, kind, repo, source,
   branch, task, worker, stale, running. Without a token the field is the
   plain text search as today; with one it shows the tokens as chips.
   Rejected: chips without typed syntax; SQL-like syntax.
2. **Nested Filter menu**: the top level lists the groups `Status`,
   `Agents ▸`, `Kind ▸`, `Repository ▸`, `Board`, `View`, `Bookmarks ▸`; a
   submenu opens on hover or → with checkboxes, counts and All / None;
   two levels at most. Every pick writes its token into the field, and
   editing the field updates the ticks. Rejected: one long panel.
3. **Agents**: one checkbox per live agent with avatar, name and task
   count, plus `Only mine`; subagents fold into their parent session.
4. **Bookmarks**: ★ beside the field saves the current query under a name
   in the hub settings (all browsers); `Bookmarks ▸` lists, applies,
   renames and deletes them. The query is always mirrored as `?q=` in the
   URL hash, so a link restores it. Rejected: bookmarks per browser.
5. **One parser** serves the Tasks views and the Match filter panel of
   125.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔎 A · Syntax"]
        A1["🧩 Parser and evaluator"] --> A2["🏷️ Chips in the field"]
        A2 --> A3{"🧪 Unit green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🎛️ B · Menu and bookmarks"]
        B1["📂 Nested Filter menu with Agents"] --> B2["⭐ Bookmarks and ?q= in the URL"]
        B2 --> B3{"🧪 Unit and E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Syntax

- [x] `agent:Main,Stage status:open -kind:queue jellyfin` shows exactly
      the open tasks of Main or Stage that are not queue jobs and contain
      `jellyfin`.
- [x] `(agent:Store OR repo:gui) status:waiting` evaluates the group.
- [ ] A query without tokens behaves as today's text search; a malformed
      token is shown as an error chip and the rest still applies.

### Menu

- [ ] Ticking two agents under `Agents ▸` writes `agent:A,B` into the
      field; deleting the token unticks them.
- [ ] Subagents appear under their parent session, not as own rows.

### Bookmarks

- [ ] ★ saves a query by name; it is listed in another browser and
      applies on click; rename and delete work.
- [ ] Opening `#tasks/board?q=agent:Main` shows the board filtered, and
      changing the filter updates `?q=`.

### Tests

- Unit:
  - [x] Parser, evaluator, menu-to-token sync and URL round trip (node).
- Integration:
  - [x] Bookmarks saved and read through the hub settings API.
- E2E:
  - [ ] A Tasks spec types a complex query, ticks agents, saves and
        reopens a bookmark and loads a `?q=` link.
