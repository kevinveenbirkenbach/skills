# 198 - Master Cleanup

## User Story

As the operator, I want one cleanup button that lists everything the host
can safely give back, from dead queue jobs to merged worktrees, as a
checklist with sizes and risk colours, so that I free space in one
deterministic step instead of running five cleanup skills by hand.

## Decisions (operator-confirmed 2026-12-03; do not re-litigate)

1. **Placement**: a recycle icon in the top bar right of the radio and the
   speech bubbles; it moves into the bottom dock of requirement 199, which
   follows this one at once. Rejected: dock first (blocks the cleanup on the
   redesign), command palette only (hard to find).
2. **Colour and pulse**: the fill is the worst risk of the checked items,
   blue for low, orange for medium, red for high, live while ticking; the
   ring is the urgency from the Resources matrix (disk and RAM band). The
   icon pulses with the urgency: 60 beats per minute at rest, rising
   linearly to 180 at the critical band; no pulse under
   `prefers-reduced-motion`. Rejected: risk only, urgency only.
3. **Preset**: the sheet opens with every blue and orange item ticked; red
   items are listed unticked; each tick can be changed.
4. **One plan, existing mechanisms**: `master.py plan` merges the dry runs of
   the existing skills into one JSON plan with stable item ids; `master.py
   apply --id ...` runs only the picked ids through the skill that owns
   them, each re-checked before it is removed. No new deletion logic.
5. **Queue timing kept**: the queue part starts a `kvb-org-queue-cleanup`
   round; its two 15 minute radio windows stay, and the sheet shows the
   earliest delete time instead of deleting at once.
6. **Released worktrees**: a worktree is offered only when `pkgmgr gc`
   reports its branch merged into its upstream line and it holds no staged,
   unstaged or untracked change; a dirty or unpushed worktree never appears.
7. **Signed apply**: Apply goes through the operator's passkey signature as
   the branch delete sheet does (requirement 194); orange and red items
   need it, blue items too when they delete files outside `/tmp`.
8. **Existing buttons fold in**: the branch delete sheet and the queue
   cleanup schedule open as sections of the master sheet; their old entry
   points link to it.
9. **Never offered**: `make system-purge`, `make clean-cache`,
   `worktree-prune`, the shared cache stack, another session's live items.
10. **After 200**: built once requirement 200 has given pkgmgr its cleanup
    commands; every repository-level item comes from a `pkgmgr ... --json`
    dry run.
11. **sudo items** (`journalctl --vacuum-time=14d`, `paccache -rk2`,
    coredumps, `flatpak uninstall --unused`): a tick adds one `CLI ONLY`
    operator row each with the exact command; sizes come from read-only
    probes.

### Items and risk

| Risk | Item | Owner skill |
| --- | --- | --- |
| blue | dead queue jobs and orphaned job logs | `kvb-org-queue-cleanup` |
| blue | scratch dirs of ended sessions, `/tmp` logs released by their session | `kvb-cleanup` |
| blue | `uv cache prune`, `pre-commit gc`, pip and npm caches | `kvb-cleanup` |
| blue | Playwright transform cache in the dev container | `i8-cleanup` |
| blue | dangling images, unused networks, trash, thumbnail cache | `kvb-cleanup` |
| blue | stale remote-tracking refs, `nix gc` | `kvb-pkgmgr-gc` |
| blue | coredumps (sudo: operator row) | `kvb-cleanup` |
| orange | merged clean worktrees with their branches, merged branches | `kvb-pkgmgr-gc` |
| orange | merged clean `.state/` clones, `gc --objects`, `worktree prune --safe` | `kvb-pkgmgr-gc` |
| orange | containers, networks and images of compose projects whose directory is gone | `kvb-pkgmgr-gc` |
| orange | ignored build output (`clean --ignored`, secrets excluded) | `kvb-pkgmgr-gc` |
| orange | `docker builder prune --filter until=24h`, orphaned `<project>/debian` images | `i8-cleanup` |
| orange | old Playwright browsers, VS Code storage of deleted workspaces | `kvb-cleanup` |
| orange | journal vacuum, `paccache -rk2`, unused flatpaks (sudo: operator rows) | `kvb-cleanup` |
| orange | legacy and removed skill directories | `kvb-skill-cleanup` |
| orange | done register rows older than 7 days, archived | `kvb-org-rasci` |
| red | volumes of compose projects whose directory is gone, volumes of a whole stack | `kvb-pkgmgr-gc`, `i8-cleanup` |
| red | LibreTranslate and Ollama models, act toolcache, swarm images | `i8-cleanup` |
| red | Claude transcripts older than 30 days | `kvb-cleanup` |

## Approach

```mermaid
flowchart TD
    subgraph A["🛠️ A · Plan"]
        A1["📋 master.py plan: merge dry runs"] --> A2{"🧪 Unit tests green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🎛️ B · Sheet"]
        B1["♻️ top bar icon, fill, ring, pulse"] --> B2["☑️ checklist with preset and sizes"]
        B2 --> B3["🔑 signed apply, queue windows shown"]
        B3 --> B4{"🧪 Unit and E2E green?"}
        B4 -- "🔴 no: fix" --> B1
    end
    B4 -- "🟢 yes" --> BF{"💬 Operator feedback with screenshots?"}
    BF -- "✏️ changes" --> B1
    BF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK, then 199"]
```

## Acceptance Criteria

### Plan

- [x] `master.py plan --json` lists each item with id, area, size, risk,
      owner skill and what breaks if wrong; two runs on an unchanged host
      give the same ids.
- [x] A worktree with an untracked file or an unmerged branch is absent
      from the plan.
- [x] `master.py apply --id <id>` re-checks the item and refuses it when it
      changed since the plan.

### Sheet

- [x] The top bar shows the recycle icon right of the speech bubbles.
- [x] The sheet opens with every blue and orange item ticked and every red
      item unticked; the icon's fill follows the worst ticked risk.
- [ ] ~~The ring follows the Resources urgency; the pulse runs at 60 per
      minute at rest and 180 at the critical band, and stops under reduced
      motion.~~ superseded by 274 (operator pick 2026-12-09)
- [x] A queue item shows its earliest delete time from the open round
      (`tests/test_master_cleanup.py`, `tests/test_hub_master_sheet.py`).
- [ ] ~~The branch delete sheet and the queue cleanup schedule open as
      sections of the master sheet.~~ superseded by 224 and 275 (operator
      pick 2026-12-09)

### Tests

- Unit:
  - [x] Plan merge, stable ids, the released-worktree filter, the pulse
        mapping from urgency to 60 to 180 per minute.
- Integration:
  - [x] `master.py plan` on a fixture repository with a merged clean
        worktree, a dirty one and an unmerged one offers only the first.
- E2E:
  - [x] Ticking a red item turns the icon red; unticking it turns it back;
        Apply asks for the signature.
