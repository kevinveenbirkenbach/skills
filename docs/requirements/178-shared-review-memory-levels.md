# 178 - Shared Review Memory with Review Levels

## User Story

As the operator, I want every review result stored once per content, with
the model, effort and tier it was made at, so that no clone reviews the same
blob twice and a higher gate re-reviews only what was judged below its level,
keeping tokens and run time low.

## Decisions (operator-confirmed 2026-12-02; do not re-litigate)

1. **Level per record**: every file, diff and verdict record keeps tier,
   model and effort. A record counts when its level is at or above the one
   required: effort low < high < max; model by rank Haiku < Sonnet < Opus <
   Fable (unknown models: same name only). Below it, only that file or
   finding reruns at the required level. Rejected: always reviewing at the
   highest level (tokens on every push).
2. **One store for all clones**: SQLite `<council root>/review.sqlite3`
   (WAL, busy timeout) replaces `.git/kvb-review-cache.json`,
   `.git/kvb-review.json` and the folder `<council root>/security-cache/`.
   Keys stay content-addressed (blob, patch id, tree), so side worktrees and
   the line clone share reviews. Rejected: JSON per clone (three formats,
   whole-file rewrite under lock, no sharing).
3. **Migration**: `review_store.py migrate` imports the old JSON stores into
   SQLite and renames them `*.migrated`. `install.sh` runs it before copying,
   over the council root and every repository under the roots it is given
   (default `~/Repositories`, depth-bounded); a store missed there is
   imported the first time review.py opens its repository. Idempotent: a
   second run imports nothing.
4. **Out of scope**: hunk-level memory and script lenses per file (both
   rejected in the brainstorm of 2026-12-02 for this step).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🗄️ A · SQLite store"]
        A1["🧩 review_store.py: tables, WAL, round trip"] --> A2{"🧪 Unit tests green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["📶 B · Levels"]
        B1["🎚️ level per record, reuse at or above, rerun below"] --> B2{"🧪 Integration green?"}
        B2 -- "🔴 no: fix" --> B1
    end
    B2 -- "🟢 yes" --> C1
    subgraph C["🚚 C · Migration"]
        C1["📦 migrate JSON stores, install.sh runs it"] --> C2{"🧪 Migration in a temporary HOME green?"}
        C2 -- "🔴 no: fix" --> C1
        C2 -- "🟢 yes" --> CF{"💬 Operator feedback?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Levels

- [x] A MEDIUM push review followed by a FULL merge on the same tree reruns
      the judging lenses at effort high; a second FULL merge reruns nothing.
- [x] A FULL record satisfies a later MEDIUM or SMALL review (no rerun).
- [x] A skeptic verdict made at Sonnet does not count where Opus is
      required.

### Store

- [x] A review in clone X, then the same blobs in clone Y: Y starts no lens.
- [x] Stamps and the MEDUSA scan cache read and write through the same file;
      the push hook (`review.py status`) answers from it.

### Migration

- [x] `review_store.py migrate` on old JSON stores: every record present in
      SQLite, old files renamed `*.migrated`; a second run imports 0.
- [x] `make install` runs the migration before copying and refuses to copy
      when it fails.

### Tests

- Unit:
  - [x] Level comparison, store round trip, migration on temporary stores.
- Integration:
  - [x] review.py run, verdict, stamp and status across two clones on one
        store.
  - [x] install.sh migration in a temporary HOME.
- E2E:
  - n/a: no hub change.
