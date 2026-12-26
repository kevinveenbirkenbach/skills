# 135 - Match Card Pull Request Diffs

## User Story

As the operator, I want every Match card that names a pull request to show
that PR's diff against its base branch, so that I can inspect what a merge
would land before I accept it.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **Host fetch**: the host GitHub client fetches the diff with the
   operator's own `gh` login, never the hub container and never an agent;
   the agent's card text only names which PR. Rejected: the agent attaching
   the diff (the hub cannot verify it matches what merges); a live fetch on
   open (needs a new hub-to-host request path).
2. **Every PR reference**: every card whose PR references (req 133
   `PrLinks.refs`, at most 3) name a PR gets its diff, one per PR. Rejected:
   only `gh pr merge` cards.
3. **Pinned sha**: a `gh pr merge ... --match-head-commit <sha>` card shows
   the diff of `<base>...<sha>`, what the command would merge; every other
   card shows the PR's current head. When the PR head no longer equals the
   pinned sha, a red line reads `head moved to <short sha>`; Accept stays
   allowed (gh refuses the merge itself). Rejected: blocking Accept.
4. **Same viewer, capped**: the diff renders in the existing card diff
   viewer (file list, folding, focus-mode walk). Past the cap (per file
   400 lines, per card 3000 lines), a file shows name, +/- counts and a
   GitHub link. Rejected: file list only.
5. **Cache**: diffs are cached by `owner/repo@base...sha`; a fetched sha is
   never fetched again, so a card costs one GitHub call per PR per new head.
6. **A wait with an end** (operator 2026-12-24, chat): while a diff is not
   here the card shows a slowly turning hourglass and counts down to the next
   GitHub sync, `Diff loads in 3:20 min`, and `Diff loads now` while that
   sync runs. The host's timer runs by the clock, so the page counts by
   itself and the hub serves no extra field.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📥 A · Fetch"]
        A1["🔎 Hub lists wanted PR refs of open cards"] --> A2["🐙 Host gh fetches base...sha with patches"]
        A2 --> A3["🗄️ Cache by owner/repo@base...sha"]
        A3 --> A4{"🧪 Unit and integration green?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🃏 B · Card"]
        B1["🧩 Diff viewer per PR, caps, moved-head line"] --> B2{"🧪 E2E green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Fetch

- [x] The hub lists the wanted PR refs of open cards (repo, number, pinned
      sha or none) at one endpoint; the host GitHub client reads it each
      tick.
- [x] For each wanted ref without a cached diff, the host client runs
      `gh api repos/<o>/<r>/pulls/<n>` (base branch, head sha) and
      `gh api repos/<o>/<r>/compare/<base>...<sha>` (files with patches),
      and stores the result under `<o>/<r>@<base>...<sha>`.
- [x] A repo the operator's gh cannot read yields a stored error
      (`gh: <first line>`), shown on the card instead of the diff, and is
      retried no sooner than 10 minutes later.
- [x] Owner, repo and number match req 133's strict parts before any gh
      call; anything else is never fetched.

### Card

- [x] A command card `gh pr merge 44 --repo a/b --match-head-commit <sha>`
      shows the diff of `<base>...<sha>` in the card's diff viewer, with
      file list and folding.
- [x] A card whose PR head moved past its pinned sha shows the pinned
      diff and the line `head moved to <short sha>`.
- [x] A card naming two PRs shows two diffs, each titled with its
      `owner/repo#number`.
- [x] A file over 400 lines, or files past 3000 lines per card, show name,
      +/- counts and a GitHub link instead of the patch.
- [x] While no diff is cached yet, the card shows the hourglass and the
      countdown of decision 6 instead of an empty viewer; its rhythm is the
      one of the host's timer (`tests/test_hub_match_pr_diffs_page.py`).
- [x] GitHub PR cards (req 125) keep their own file view and get no second
      diff.

### Tests

- Unit:
  - [x] Wanted-ref extraction from cards, pinned sha parsing, cache key,
        cap logic, error and retry timing.
  - [x] Host client: gh calls built from a wanted ref, compare response
        mapped to the viewer's file format (stubbed gh).
- Integration:
  - [x] The hub endpoint lists wanted refs from seeded cards, and a stored
        diff reaches the card payload.
- E2E:
  - [x] A seeded `gh pr merge` card with a stored diff shows the file list
        and patch at 1920, 1366 and 390 without horizontal overflow; the
        moved-head line shows when the stored head differs.
