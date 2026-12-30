# 159 - Review Tiers and Configurable Models

## User Story

As the operator, I want `kvb-code-review` to spend tokens by the size, risk
and destination of a change, with models I can set per lens and harness, so
that deterministic checks always run and expensive judging runs only where
it pays.

## Decisions (operator-confirmed 2026-11-30; do not re-litigate)

1. **Automatic tier**: `review.py` picks SMALL, MEDIUM or FULL from the diff
   size, risky paths and the destination; the stamp records the tier and the
   push hook demands the tier the destination needs. The operator can raise
   or lower the tier of one review. Rejected: by destination only; a manual
   pick on every review.
2. **SMALL**: every deterministic script lens plus one Haiku reviewer for
   standards and legal together; a skeptic only for a critical or high
   finding; no harness skills. The model's name is replaced by the row
   `review-reader` of the routing matrix (479).
3. **MEDIUM**: for a diff over 400 lines (configurable) or risky paths
   (hooks, permission and sandbox config, signing and approval code, CI,
   secret handling): the script lenses, standards on Sonnet, legal on Haiku,
   the harness `code-review`, `security-review` only for risky paths,
   skeptics only for critical or high findings. The models' names are
   replaced by the rows `review-standards` and `review-legal` of the routing
   matrix (479).
4. **FULL**: today's review with every lens, harness skill and skeptic,
   only for a merge into the default branch and for a release or tag push.
5. **Effort by occasion**: low for a push review (SMALL and MEDIUM), high
   for a merge into the default branch, max for a release; it applies to
   every judging subagent and harness skill.
6. **Model table**: one table sets the model per lens and tier; defaults:
   legal Haiku, standards Sonnet, skeptics Sonnet with Opus only in the
   blocker role on a critical finding. Rejected: the default model
   everywhere. Replaced by requirement 479: the routing matrix holds one row
   per part of a review.
7. **Editable for every harness**: the Orchestrator's settings edit the
   table for Claude Code, Codex, Gemini CLI and any other harness, each with
   its own editable model list, every model selectable per lens; the table
   is a host file that can also be edited by hand and holds no secret.
   Replaced by requirement 479: the hub edits the rows of the routing matrix.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🪜 A · Tiers"]
        A1["📏 Tier from size, paths and destination"] --> A2["🔐 Stamp with tier, hook demands it"]
        A2 --> A3{"🧪 Unit and integration green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🎛️ B · Models"]
        B1["🗂️ Model and effort table per lens, tier and harness"] --> B2["⚙️ Editor in the Orchestrator settings"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots and a real review?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Tiers

- [x] A 30-line push to a feature branch runs SMALL without a harness lens,
      its reviewer on Haiku at effort low.
- [x] A change to a hook runs MEDIUM with `security-review`.
- [x] A merge into `master` demands a FULL stamp at effort high; the push
      hook refuses a SMALL stamp there.
- [x] A release or tag push demands a FULL stamp at effort max.

### Models

- [x] Setting the standards lens to a Codex model for the Codex harness in
      the hub settings makes the next Codex review brief name that model.
- [x] The table file holds no secret and a hand edit shows in the hub.

### Tests

- Unit:
  - [x] Tier choice at the size and path boundaries, effort by occasion,
        hook tier check, table defaults, negative control with a SMALL
        stamp accepted for a merge.
- Integration:
  - [x] Settings edit to table file to review brief.
- E2E:
  - [x] The settings table at 1920 and 390.
