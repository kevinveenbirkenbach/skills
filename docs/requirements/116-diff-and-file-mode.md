# 116 - Diff and File Mode

## User Story

As the operator, I want to switch each file of a Match card or task popup
from its diff to the whole file, highlighted or rendered, so that I can
read the result of a change and not only its lines.

## Decisions (operator-confirmed 2026-11-28; do not re-litigate)

1. **Two buttons per file**: every file in Match cards and task popups
   has `Diff`, the default, and beside it `File`.
2. **New version, Old on demand**: File shows the whole new version (from
   the staged tree, the worktree or the commit); an Old and New switch
   shows the version before the change. Rejected: the new version only.
3. **Interpret as much as is safe**:
   - code and other standard files: highlighting only, rendered on the
     server with Pygments into CSS classes;
   - Markdown: rendered with raw HTML switched off, its Mermaid blocks
     drawn as diagrams;
   - HTML: the plain file in a sandboxed iframe without scripts; CSS
     applies, JavaScript and network loads are blocked.
4. **Lazy**: the renderers load on the first File click; Mermaid only when
   the file holds a diagram.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["📄 A · File endpoint"]
        A1["📥 Whole file, old or new"] --> A2["🖍️ Highlight and Markdown on the server"]
        A2 --> A3{"🧪 Unit and integration green?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🖥️ B · File mode"]
        B1["🔀 Diff and File buttons"] --> B2["🧜 Lazy Mermaid, sandboxed HTML"]
        B2 --> B3{"🧪 E2E green?"}
        B3 -- "🔴 no: fix" --> B1
        B3 -- "🟢 yes" --> BF{"💬 Operator feedback on screenshots?"}
        BF -- "✏️ changes" --> B1
    end
    BF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, hand-over"]
```

## Acceptance Criteria

### File

- [ ] Every file of a Match card and a task popup shows `Diff` active and
      `File` beside it.
- [ ] File shows the whole new version; the Old and New switch swaps to
      the old one.

### Rendering

- [ ] A `.py` file shows highlighted tokens as CSS classes, no inline
      styles.
- [ ] A `.md` file shows rendered headings, raw HTML stays text, and a
      Mermaid block becomes an SVG diagram.
- [ ] An `.html` file holding a `<script>` renders in a sandboxed iframe
      without running it, its CSS applied, no network request leaving it.

### Speed

- [ ] No renderer loads before the first File click; Mermaid loads only
      for a file with a diagram.

### Tests

- Unit:
  - [x] Highlighting and Markdown rendering with raw HTML off (Python).
- Integration:
  - [ ] The file endpoint returns the old and the new version of a staged
        and of a committed file.
- E2E:
  - [ ] A Match spec switches a `.py`, a `.md` with Mermaid and an `.html`
        with a script to File and checks the rendering and the lazy load.
