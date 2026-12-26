# 174 - Review Flags Text-Presence and Value-Pinning Tests

## User Story

As the operator, I want kvb-code-review and the kvb-git-diff pre-card check
to flag tests that only check for text or restate config values, and every
added waiver for them, so that I no longer deny cards for such tests.

## Decisions (operator-confirmed 2026-12-02; do not re-litigate)

1. **Rules file and waiver check**: `skills/kvb-code-review/tests.md` holds
   the test rules; the `standards` and `reviewer` lenses may cite it in
   every repository, next to the repository's own standards. A script lens
   `waivers` (`scripts/waivers.py`) flags every ADDED
   `nocheck: test.text-presence` or `nocheck: test.value-pinning` line; the
   finding demands deleting the test, never waiving it. Rejected: rules in
   the brief only (an LLM misses a waiver); a full pattern scanner in Skills
   (Quality owns the lint).
2. **Severity high**: every such finding is high, so a confirmed one blocks
   the push stamp. Rejected: medium (reported only).
3. **Pre-card**: kvb-git-diff runs `waivers.py --staged` before
   `approval.py request`; a hit stops the card until the test is deleted.
4. **Shapes the rules name**: assertIn or assertTrue on `read_text()` of a
   static file, offender lists of fixed strings, `startswith` on raw blocks,
   snapshot keys copying a static file, tables restating config values.
   Absence-scan lints (a forbidden pattern across many files) stay allowed.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📜 A · Rules and lens wiring"]
        A1["🧩 tests.md, standards and reviewer cite it"] --> A2{"🧪 Unit tests green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🚫 B · Waiver lens and pre-card step"]
        B1["🔎 waivers.py, lens waivers, kvb-git-diff step"] --> B2{"🧪 Unit and integration green?"}
        B2 -- "🔴 no: fix" --> B1
        B2 -- "🟢 yes" --> BF{"💬 Operator feedback?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Rules

- [x] `tests.md` names the five shapes of decision 4, each with one bad and
      one good example, and the absence-scan exception.
- [x] `review.py brief --lens standards` and `--lens reviewer` list the
      `tests.md` sections among the citable ones in any repository.

### Waivers

- [x] `waivers.py --repo <r> --staged --json` prints one high finding per
      added `nocheck: test.text-presence` or `nocheck: test.value-pinning`
      line with path and line; exit 1 on hits, 0 without.
- [x] A removed or unchanged waiver line yields no finding.
- [x] `review.py run` runs the lens `waivers`; its findings show in the
      verdict as high and block `stamp`.

### Pre-card

- [x] kvb-git-diff `SKILL.md` step 2 runs `waivers.py --staged` before
      `request`; a hit means no card.

### Tests

- Unit:
  - [x] `waivers.py` on a temporary repository: added, removed and
        unchanged waiver, other nocheck kinds ignored.
  - [x] `brief` cites `tests.md`.
- Integration:
  - [x] `review.py run` and `verdict` on a temporary repository with an
        added waiver end `blocked`.
- E2E:
  - n/a: no hub or UI change.
