# 182 - Diffs Tab in Controls

## User Story

As the operator, I want to set under Controls when cards show their diff, so
that long diffs on routine commands stop flooding Match and the inbox.

## Decisions (operator-confirmed 2026-12-03; do not re-litigate)

1. **A + D**: a Diffs tab under Controls sets per card kind (Commit,
   Commit-tree, Review, Ask, Command) one mode: `open`, `folded` or
   `files` (file list only), plus a size threshold in lines above which a
   diff starts folded. Rejected: A alone (no risk view), the agent attaching
   its own diff (the hub cannot verify it matches what merges).
2. **Default "risk first"** (D): risky files (secrets rules, workflows,
   hooks, settings, deletions) open, every other file folded.
3. **Hub-wide**: the setting lives in the hub settings and holds for every
   browser. Rejected: per browser.
4. **[Symbols over text](../design-rules.md#symbols-over-text)**: each mode is an icon in a segmented switch, its
   meaning in the tooltip (design rule of 12-03).

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["⚙️ A · Setting"]
        A1["💾 settings.diffs schema + defaults"] --> A2{"🧪 Unit tests green?"}
        A2 -- "🔴 no: fix" --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🎛️ B · Controls tab"]
        B1["🗂️ Diffs tab: kind x mode switch, threshold"] --> B2{"🧪 Unit + E2E green?"}
        B2 -- "🔴 no: fix" --> B1
    end
    B2 -- "🟢 yes" --> C1
    subgraph C["🃏 C · Cards"]
        C1["📂 Match, inbox and review cards follow the mode"] --> C2{"🧪 Tests green?"}
        C2 -- "🔴 no: fix" --> C1
        C2 -- "🟢 yes" --> CF{"💬 Operator feedback (screenshots)?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> D1["🏁 MEDUSA, install, E2E, commit with operator OK"]
```

## Acceptance Criteria

### Setting

- [x] `settings.diffs` holds `{kind: mode}` for the five kinds and `threshold` (lines); an unknown kind or mode is refused with 400 (`diffmodes.py` diffs_setting).
- [x] Default: every kind `risk`, threshold 400 (`diffmodes.py` DEFAULTS).

### Controls

- [x] Controls shows a Diffs tab; each kind has an icon switch `risk` / `open` / `folded` / `files`, every icon with a tooltip (`page-diffmodes.js`).
- [x] A change saves to the hub at once and holds after a reload in another browser (hub settings, `saveDiffs`).

### Cards

- [x] A Match commit card of a kind set to `files` shows the file list and no patch (`page-match.js` fileDetails, `page-diff.js` diffBlock).
- [x] In `risk` mode a file under `.github/workflows/` opens, a plain `.md` file stays folded (`diffmodes.js` RISKY).
- [x] A diff over the threshold starts folded whatever the mode, `files` aside.

### Tests

- [x] Unit: settings validation, mode resolution per file (`risk` rules), threshold (`test_diff_modes.py`, negative control without the workflow rule).
- [x] Integration: `/api/settings` round trip of `diffs` (`test_diff_modes.py` TestHubDiffs); the page resolves the mode per file from the snapshot's settings, so the snapshot carries no extra field.
- [x] E2E: switch a kind to `files` in Controls, a commit card in Match shows only the file list (`test_diffs_tab_e2e.py`, runs after the install).
