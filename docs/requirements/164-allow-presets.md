# 164 - Allow Presets

## User Story

As the operator, I want the "Allow similar commands" dialog to offer a few
ready rules to pick from, so that I can allow a family of commands without
reading a regex or setting every word.

## Decisions (operator-confirmed 2026-12-01; do not re-litigate)

1. **Presets + fold**: up to three preset cards, the recommended one first
   and chosen; each card names how many recent asks it allows and shows up
   to two example commands. The per-word editor, the regex, the live count,
   tool and directory fold behind "Customize". Rejected: the flat editor of
   requirement 136 as the first view.
2. **Within the cap**: a preset the hub refuses (over 300 characters or not
   compiling) is never offered; duplicates collapse.
3. **No empty bars**: only a word that can be a path gets a directory field,
   hidden unless its class is "any path below".

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🪄 A · Presets"]
        A1["🧮 Picks per preset, suggest each"] --> A2["🃏 Cards, Customize folded"]
        A2 --> A3{"🧪 E2E green?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> AF{"💬 Operator feedback with screenshots?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### Dialog

- [x] At most three `.allow-preset` cards; the first carries Recommended and
      `aria-pressed="true"`.
- [x] Each card lists one or two example commands and its count.
- [x] `.allow-custom` is closed while presets exist and opens when none do.
- [x] No visible `.allow-dir` for a word whose class is not a path.

### Tests

- Unit:
  - n/a: the presets are page code; the page checks parse it.
- Integration:
  - n/a: the server answer is requirement 136's suggest route, unchanged.
- E2E:
  - [x] `test_rules_regex_wizard_e2e.py`: presets, folded editor, no bars,
        then the word edits and the signed rule as before.
