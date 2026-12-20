# 413 - Lane scratch dies at hand-back, merged sidetrees get swept

## User Story

As the operator, I want a subagent lane's scratch copies to disappear when the lane hands back, and finished sidetree clones to be offered for deletion on their own, so that /tmp (tmpfs, which costs RAM) and the disk do not fill up with leftovers until a cleanup order is needed.

## Decisions (operator-confirmed 2026-12-19; do not re-litigate)

1. **Both parts** (pick 805b2399, cleanup order 6ae2c6e3): lane scratch is removed at hand-back and a time-to-live (TTL) sweep finds stale sidetrees. Rejected: no requirement, because on 2026-12-19 the Skills session alone left 1.9 GB of lane copies in tmpfs and 12 merged clones (0.75 GB) in `skills/.state` that only a manual order removed. Rejected: the scratch part alone, because it leaves the disk creep of finished clones.
2. **Scratch lives in one lane folder**: a `kvb-org-parallel` brief names `<session scratchpad>/lanes/<task>/` as the only place for copies, mutants and negative controls. Logs that a report cites go to the log directory, never into the lane folder, so deleting the folder loses no evidence.
3. **The parent deletes, not the lane**: right after the hand-back, the parent copies the cited logs out and removes the lane folder; a lane that hands back while its own background work still runs keeps its folder until that work reports. Rejected: the lane deletes its own folder, because a lane that dies mid-run never reaches that step.
4. **The sweep only proposes**: `kvb-git-gc` lists sidetree clones whose HEAD is contained in a declared line, whose `git status --porcelain` is empty (untracked files included), that no `objects/info/alternates` file under the scanned roots points into, and whose last commit is older than the TTL. Each sweep becomes one cleanup card; nothing is deleted without the pick. Rejected: automatic deletion, because a clone can hold the only copy of an untracked draft (three such drafts surfaced on 2026-12-19).
5. **TTL is configured, not fixed**: the TTL in days and the scanned roots come from the gc configuration; there is no default in code.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement 413"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧹 A · Lane scratch"]
        A1["📝 Brief names the lane folder"] --> A2["🗑️ Parent removes it after hand-back"]
        A2 --> A3{"🧪 Tests green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🧭 B · Sidetree sweep"]
        B1["🔎 gc lists merged, clean, unreferenced, stale clones"] --> B2["🃏 One cleanup card per sweep"]
        B2 --> B3{"🧪 Tests green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on a real sweep?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Lane scratch

- [ ] The brief template of `skills/kvb-org-parallel/SKILL.md` names `<session scratchpad>/lanes/<task>/` as the lane's only scratch place and the log directory for cited logs.
- [ ] `skills/kvb-org-parallel/teardown.md` step 7 removes the lane folder after the cited logs are copied out, and keeps it while the lane's background work still runs.
- [ ] After a lane hands back, its lane folder no longer exists and every log its report cites still does (integration test over a fake lane).

### Sidetree sweep

- [ ] The sweep lists a clone whose HEAD is in a line, whose status is empty and that is older than the TTL (unit).
- [ ] The sweep skips a clone with an untracked file, one with a modified file, one whose HEAD is in no line, one younger than the TTL and one that an alternates file points into (unit, one case each).
- [ ] The sweep refuses to run when the TTL or the roots are missing from the configuration (unit).
- [ ] A sweep with candidates produces exactly one cleanup card that lists each clone with its size, line and last commit date; a sweep without candidates produces none (integration).
- [ ] Nothing is deleted before the pick; after the pick, exactly the listed clones are gone (integration).

### Tests

- Unit: the sweep's filters, TTL and configuration refusal as listed above.
- Integration: a fake lane hand-back and a sweep over a temporary root with prepared clones.
- E2E: n/a: the sweep has no hub page; its card is an ordinary decision card.
