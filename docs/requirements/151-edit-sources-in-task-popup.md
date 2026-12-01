# 151 - Edit Sources in the Task Popup

## User Story

As the operator, I want to edit, create and comment on GitHub PRs, issues
and OpenProject work packages in the Orchestrator's task popup, so that the
Orchestrator is the one spot where I work on everything.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **Task popup**: PRs, issues and work packages open in the same popup as
   agent tasks, with their fields editable in place. Rejected: inline
   editing on the card, too cramped at 390 px.
2. **Fields**: GitHub items edit title, body, state, labels, assignees and
   milestone; work packages also edit dates, version and every custom
   field from the schema of req 145.
3. **Create**: "New" in the Tasks toolbar opens an empty popup with a
   repository or project picker and creates an issue or work package.
4. **Comments**: the popup shows the item's comment thread; a reply field
   with history and cloud (req 141) answers there.
5. **Sign each save**: one Save is one passkey-signed job that the host
   client runs, as in req 126; a host Allow is needed only for close, merge
   and delete. Rejected: Allow on every edit, too slow; unsigned text
   edits, too weak a trail.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["✏️ A · Edit"]
        A1["🧩 Editable popup for GitHub and OpenProject"] --> A2["🔐 Signed save job, host client writes"]
        A2 --> A3{"🧪 Unit and integration green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["➕ B · Create and comment"]
        B1["🆕 New item from the toolbar"] --> B2["💬 Comment thread and reply"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Edit

- [x] Changing title and a label of a fixture PR in the popup sends one
      signed job carrying both changes.
- [x] A custom field of a fixture work package is editable and written
      back through the host client.
- [x] When the source changed since the popup opened, Save shows both
      versions instead of overwriting.
- [x] A job without a valid passkey signature is refused by the host
      client.

### Create and comment

- [ ] "New" creates an issue in a picked repository and a work package in
      a picked project; both appear after one sampler run.
- [x] A reply in the popup lands in the item's comment thread.

### Tests

- Unit:
  - [x] Field diff to job, conflict detection, field set per source,
        negative control with the signature check off.
- Integration:
  - [x] Stubbed gh and OpenProject API: edit, create and comment through
        the host client.
- E2E:
  - [ ] Edit, create and reply in the popup at 1920 and 390.
