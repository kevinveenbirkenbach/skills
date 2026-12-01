# 153 - Links Written Back

## User Story

As the operator, I want to link PRs, issues, work packages and agent tasks
in the task popup and have the links written into GitHub and OpenProject,
so that every tool sees the same links.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **Write back to source**: a link picker in the popup writes each link
   where its source keeps links: a PR or issue to a work package becomes an
   OpenProject GitHub link or relation on the work package and `OP#<id>`
   in the PR or issue text; an issue to a PR becomes `Closes #<n>` in the
   PR body. Rejected: hub-only links, invisible outside; both, two truths.
2. **Agent tasks**: an agent task to a PR or work package is kept as a task
   reference in the register, the one link no source can carry.
3. **Unlink**: removes the same spots again and needs the host Allow.
4. **Collectors follow**: collector cards (req 146) come from these links
   on the next sampler run; no extra state.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🔗 A · Links"]
        A1["🧩 Link picker in the popup"] --> A2["✍️ Write link into GitHub text and OpenProject"]
        A2 --> A3{"🧪 Unit and E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback on screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Link

- [ ] Linking a fixture PR to work package 123 writes `OP#123` into the PR
      text and a GitHub link on the work package; one sampler run later a
      collector card shows both.
- [x] Linking an issue to a PR writes `Closes #<n>` into the PR body.
- [x] Linking an agent task to a PR stores the reference in the register.
- [x] Apart from the added reference, the PR or issue text stays byte for
      byte the same.

### Unlink

- [x] Unlink asks for the host Allow and removes the reference from both
      sides.

### Tests

- Unit:
  - [x] Text insertion and removal, relation job building, register
        reference, negative control with the text left unchanged.
- Integration:
  - [x] Stubbed gh and OpenProject API: link and unlink round trip.
- E2E:
  - [ ] Link and unlink in the popup at 1920 and 390.
