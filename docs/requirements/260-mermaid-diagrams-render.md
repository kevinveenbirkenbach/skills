# 260 - Mermaid Diagrams Render in Every Markdown View

## User Story

As the operator, I want the Mermaid diagrams of requirement documents and
other Markdown files drawn as diagrams wherever the hub shows them, so that
I read a requirement's approach at a glance instead of its source.

## Decisions (operator-confirmed 2026-12-06; do not re-litigate)

1. **Origin**: operator screenshot 2026-12-06 ~20:50: a decision card of
   infinito-nexus-core-78 shows `docs/requirements/140-…md` with its
   `## Approach` flowchart as a dashed source box. The hub already parses
   Mermaid blocks (`rendering.py`, `{"type": "mermaid"}`) and draws them
   with `drawMermaid` (`page-filemode.js`) from `/vendor/mermaid.min.js`
   (`handler.py`), but `orchestrator/vendor/mermaid/` was never vendored,
   so every diagram falls back to its source.
2. **Vendored like three and 3d-force-graph**: one pinned Mermaid release,
   `mermaid.min.js` plus its MIT `LICENSE`, committed under
   `orchestrator/vendor/mermaid/`; the version and the file's sha256 are
   recorded beside it and checked by a test, so a changed file fails the
   suite. No CDN: the page stays offline and inside its CSP.
3. **Strict and themed**: diagrams render with `securityLevel: "strict"`
   (no HTML labels, no click handlers) in the hub's dark or light theme.
4. **Every Markdown view**: decision card documents, Match file mode, the
   review page and any other `.md-view`; a diagram that fails to parse
   keeps its source with the parse error as its tooltip.
5. **Out of scope**: editing diagrams, other diagram languages.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Cause found: library never vendored"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> A1
    subgraph A["🧜 A · Mermaid"]
        A1["📦 Vendor pinned mermaid.min.js + LICENSE, sha256 test"] --> A2["🎨 Strict level, hub theme"]
        A2 --> A3["🗂️ Every .md-view draws its diagrams"]
        A3 --> A4{"🧪 Unit + E2E green?"}
        A4 -- "🔴 no: fix" --> A1
        A4 -- "🟢 yes" --> AF{"💬 Operator feedback (screenshots)?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> D1["🏁 Review, commit with operator OK, install, newsletter"]
```

## Acceptance Criteria

### Library

- [x] `orchestrator/vendor/mermaid/` holds `mermaid.min.js` and its
      `LICENSE`; `GET /vendor/mermaid.min.js` answers 200 with a script
      type.
- [x] A test checks the file's sha256 against the recorded pin.

### Rendering

- [x] A decision card document with a `flowchart TD` block shows an `svg`
      in place of the source; so do Match file mode and the review page.
- [x] An invalid diagram keeps its source and carries the parse error as
      its tooltip.
- [x] The diagram follows the hub's dark and light theme.

### Tests

- Unit:
  - [x] the vendored file matches its pinned sha256; negative control: a
        changed byte fails.
- Integration:
  - [x] the hub serves `/vendor/mermaid.min.js` with status 200.
- E2E:
  - [x] Chromium at 1366 and 390 px: a decision card with requirement
        140's approach shows an `svg` diagram; an invalid block shows its
        source; screenshots.
