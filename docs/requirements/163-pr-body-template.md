# 163 - PR Body Template

## User Story

As the operator, I want every agent pull request body rendered from one
template with the Quality confidence table, so that each PR states what,
why, its score, its evidence and its open points the same way.

## Decisions (operator-confirmed 2026-12-01; do not re-litigate)

1. **Template and renderer**: `kvb-git-pr-create/templates/pr-body.md.j2`
   with What, Why, Confidence (`score.py --pr-table [--commits]` of
   Quality's `kvb-quality-score`), Evidence (proven or derived), Open
   points, `Closes #n` and the `Created with` line; `scripts/body.py render`
   fills it. A repository's own `.github` pull request template keeps its
   sections and checkboxes below.
2. **Commit block from Quality**: `block.py` scores with Quality's
   `score.py`, legal and architecture read from `quality check --json`;
   until Quality is installed it keeps its own score and says so on stderr.
3. **Hook for agents only**: the pre-bash handler `body.py hook` refuses an
   agent's `gh pr create` without `--body-file`, any inline `--body`, and
   `gh pr edit` with a body flag, unless the file ends in the seal of an
   unchanged render. The operator's own PRs never pass the agent hooks.
4. **Labels**: `labels.json` already keeps one-word labels with a former
   list; no change.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📝 A · Body"]
        A1["🧩 Template and render"] --> A2["🔒 Seal and pre-bash hook"]
        A2 --> A3["⚖️ Commit block from Quality"]
        A3 --> A4{"🧪 Unit green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Render

- [x] `body.py render` writes What, Why, Confidence, Evidence, Open points,
      the kept template sections, `Closes` lines, `Created with` and the
      footers, sealed with the sha256 of the text above the seal.
- [x] Without Quality's score nothing is written (exit 2).

### Hook

- [x] `hooks.py pre-bash` runs `body.py hook` after `review_hook.py`.
- [x] Refused: no body file, `--fill`, inline `--body`, stdin, a missing or
      edited file; passed: an unchanged render, label edits, other commands.

### Commit block

- [x] With Quality installed `block.py` passes `--legal`,
      `--legal-blockers` and `--architecture` to Quality's `score.py`;
      without it, or with a report lacking a value, its own score runs.

### Tests

- Unit:
  - [x] `test_pr_body.py`: render and hook; negative control without the
        digest check fails.
  - [x] `test_block.py`: the Quality path and the fallback.
- Integration:
  - [x] `test_hooks.py`: the dispatcher runs the new handler in order.
- E2E:
  - n/a: no PR is opened in tests; the hook is driven with the real event
    shape.
