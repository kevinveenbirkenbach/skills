# 161 - Observer Skills

## User Story

As the operator, I want one observer skill per kind of GitHub signal behind
one router, so that agents watch pull request comments, checks, issues,
branches and alerts with fixed read-only calls that never ask me for
approval.

## Decisions (operator-confirmed 2026-12-01; do not re-litigate)

1. **Router**: `kvb-ci-observe` routes to its sub-skills and takes over
   `track.py` of `kvb-ci-track` (shared state, `wait`, `ack`);
   `kvb-ci-track` stays only as an alias, its script runs the moved one.
2. **Sub-skills, in this order**: `kvb-ci-observe-comments` and
   `kvb-ci-observe-prs`, then `-issues`, `-branch`, `-secrets`.
3. **Comments**: CodeRabbit, Quality, other bots and people: an open
   review thread whose last comment is not the pull request author's, and a
   conversation comment after the author's last reply. Fixes are made in
   separate worktrees; replies and resolved threads go to the hub as one
   card per pull request.
4. **Fixed read-only calls**: every observer call goes through `track.py`,
   so one allow rule in `settings.json` covers them; the rule is the
   operator's edit. Basis: 767 of 3,698 approval requests were read-only
   observation.
5. **Listing budget**: the five descriptions fit the 1,500-word listing by
   trimming six long descriptions; no trigger phrase was dropped.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["👀 A · Observers"]
        A1["🚚 Move track.py, alias"] --> A2["🌿 branch and 💬 comments targets"]
        A2 --> A3["📚 Router and five sub-skills"]
        A3 --> A4{"🧪 Unit green, budget kept?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, allow rule row"]
```

## Acceptance Criteria

### Router and alias

- [x] `skills/kvb-ci-observe/scripts/track.py` holds the tracker;
      `skills/kvb-ci-track/scripts/track.py` runs it with the same
      arguments and exit code.
- [x] `kvb-ci-observe` routes each target to its sub-skill.

### Targets

- [x] `track.py add branch <repo> <branch>` watches the runs of the branch
      head and never ends; a malformed branch name is refused.
- [x] `track.py add comments <repo> <n>` reports open unanswered review
      threads and conversation comments after the author's last reply,
      masked, and ends once the pull request is closed or merged.

### Skills

- [x] Five sub-skills exist with their commands; README places each under
      `ci`; the listing stays within 1,500 words.
- [ ] One allow rule for `track.py` in `~/.claude/settings.json`, filed as
      an operator row at the hand-over.

### Tests

- Unit:
  - [x] `test_ci_track.py`: branch, comments, alias; negative control
        without the author check reports an answered thread.
- Integration:
  - n/a: `gh` is faked; a live watch runs on the operator's allow rule.
- E2E:
  - n/a: no browser surface.
