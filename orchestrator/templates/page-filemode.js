  const MERMAID_SCRIPT = "/vendor/mermaid.min.js";
  const fileModeView = {views: new Map(), data: new Map(), painters: new Map(), mermaid: null, sources: new WeakMap(), mode: "", drawn: 0, tries: new Map()};
  const WHOLE_RETRY_MS = 3000;
  const WHOLE_TRIES = 10;

  /**
   * @param {Object} card a Match card or an inbox item.
   * @returns {Object|null} FileMode.sourceOf() with digest, the digest the listing names for the whole files: a
   * review's files_sha256, a decision's documents_sha256, "" for an ask; whole files are cached under it, so a changed
   * digest fetches and draws them anew.
   */
  function filesSource(card) {
    const source = FileMode.sourceOf(card);
    const digest = source && source.kind === "review" ? card.files_sha256 : source && source.kind === "decision" ? card.documents_sha256 : "";
    return source && {...source, digest: digest || ""};
  }

  const wholeKey = (source, path, side) => `${FileMode.route(source, path, side, false)}#${source.digest}`;
  const fileModeKey = (source, path) => `${source.kind}:${source.id}:${path}`;

  /**
   * @param {Object} card a Match card or an inbox item, as FileMode.sourceOf() takes it.
   * @param {Object} file its diff entry.
   * @returns {boolean} whether the file shows its Diff: File cannot show it, or its view is Diff (FileMode.viewOf()).
   */
  function diffShown(card, file) {
    const source = filesSource(card);
    return !source || !FileMode.fileable(file) || FileMode.viewOf(fileModeView.views, fileModeKey(source, file.path), file).mode === "diff";
  }

  /**
   * @param {Object} card a decision card or inbox item with documents (210) or pictures (483).
   * @param {Object} pictures picturesShown() of it.
   * @returns {Promise<string|null>} signing.documents_digest() of the text of every document the page fetched for it
   * under its listed digest and of its pictures, which a pick signs; null while a document is not loaded.
   */
  async function documentsShown(card, pictures) {
    const documents = card.documents || [];
    const source = documents.length ? filesSource(card) : null;
    const found = source ? documents.map((path) => fileModeView.data.get(wholeKey(source, path, "new"))) : [];
    if (found.length !== documents.length || !found.every((data) => data && typeof data.text === "string")) {
      return null;
    }
    return textDigest(canonical({...SignItems.documentsOf(documents, found.map((data) => data.text)), ...pictures}));
  }

  /**
   * @param {Object} card a Match card or an inbox item, as FileMode.sourceOf() takes it.
   * @param {Object} file its diff entry.
   * @param {Node} diffNode what Diff shows of the file.
   * @param {Function} [switched] run after each switch the operator makes in its bar.
   * @returns {Node} diffNode alone when File cannot show the file (no whole files kept, binary or withheld), else a
   * .file-mode with the Diff and File buttons, in File the Old and New switch, and what the active mode shows.
   */
  function fileModes(card, file, diffNode, switched) {
    const source = filesSource(card);
    if (!source || !FileMode.fileable(file)) {
      return diffNode;
    }
    const key = fileModeKey(source, file.path);
    const root = h("div", {class: "file-mode"});
    const paint = () => {
      const view = FileMode.viewOf(fileModeView.views, key, file);
      root.dataset.mode = view.mode;
      root.dataset.side = view.side;
      root.replaceChildren(fileModeBar(key, file, view, picked), view.mode === "diff" ? diffNode : fileWhole(source, key, file, view));
    };
    const picked = () => {
      paint();
      if (switched) {
        switched();
      }
    };
    fileModeView.painters.set(key, paint);
    paint();
    return root;
  }

  /**
   * @param {Object} card a decision card or inbox item whose documents (210) the hub keeps.
   * @returns {Node|null} one folded block per document, its text fetched at once so a pick digests every document
   * (documentsShown()), rendered as Markdown with its diagrams on the first open; the first one opens at once; null
   * without documents.
   */
  function decisionDocuments(card) {
    const source = filesSource(card);
    if (!source || source.kind !== "decision" || !(card.documents || []).length) {
      return null;
    }
    return h("div", {class: "decision-docs"}, card.documents.map((path, index) => {
      const key = fileModeKey(source, path);
      const body = h("div", {class: "decision-doc-body"});
      const paint = () => body.replaceChildren(fileWhole(source, key, {path, status: "A"}, {mode: "file", side: "new"}));
      const block = h("details", {class: "decision-doc", open: index === 0}, h("summary", {}, icon("bi-file-earmark-text"), h("code", {}, revealed(path))), body);
      fileModeView.painters.set(key, () => {
        if (block.open || body.childNodes.length) {
          paint();
        }
      });
      wholeData(source, key, path, "new");
      const once = () => {
        if (block.open && !body.childNodes.length) {
          paint();
        }
      };
      block.addEventListener("toggle", once);
      once();
      return block;
    }));
  }

  function fileModeBar(key, file, view, paint) {
    const pick = (change) => (event) => {
      event.preventDefault();
      event.stopPropagation();
      FileMode.changed(fileModeView.views, key, file, change);
      paint();
    };
    const toggle = (pressed, label, glyph, hint, change) => h("button", {type: "button", class: `btn small icon-only ${pressed ? "soft" : "ghost"}`, "aria-pressed": String(pressed), "aria-label": label, "data-tip": hint, on: {click: pick(change)}}, icon(glyph));
    const sides = FileMode.sidesOf(file);
    return h("div", {class: "file-modes", role: "group", "aria-label": `View of ${revealed(file.path)}`},
      toggle(view.mode === "diff", "Diff", "bi-file-diff", "Diff: the changed lines", {mode: "diff"}),
      toggle(view.mode === "file", "File", "bi-file-earmark-text", "File: the whole file, highlighted or rendered", {mode: "file"}),
      view.mode === "file" && sides.length > 1 ? h("span", {class: "file-sides", role: "group", "aria-label": "Version"},
        toggle(view.side === "old", "Old", "bi-clock-history", "Old: the whole file before the change", {side: "old"}),
        toggle(view.side === "new", "New", "bi-stars", "New: the whole file after the change", {side: "new"})) : null);
  }

  /**
   * @param {Object} source FileMode.sourceOf() of the card.
   * @param {string} key the file key fileModes() paints under.
   * @param {Object} file its diff entry.
   * @param {Object} view FileMode.viewOf().
   * @returns {Node} the whole file of that side: highlighted rows, rendered Markdown or the sandboxed frame of an .html
   * file; fetched once per route and listed digest (wholeData()), the first File click being the first request.
   */
  function fileWhole(source, key, file, view) {
    const data = wholeData(source, key, file.path, view.side);
    if (data === "loading") {
      return h("p", {class: "muted"}, "…");
    }
    if (!data) {
      return h("p", {class: "muted"}, "No whole file shipped for this file.");
    }
    if (data.render === "html") {
      return h("div", {class: "file-framed"}, h("iframe", FileMode.frameAttrs(FileMode.route(source, file.path, view.side, true), revealed(file.path))));
    }
    if (data.render === "markdown") {
      return fileMarkdown(data);
    }
    return h("div", {class: "diff-scroll"}, h("table", {class: "diff file-code", "data-language": data.language || null}, h("tbody", {},
      data.lines.map((line, index) => h("tr", {class: "ctx", "data-line": index + 1}, h("td", {class: "num"}, index + 1), h("td", {class: "code"}, tokenSpans(line)))))));
  }

  /**
   * @param {Object} source filesSource() of the card.
   * @param {string} key the file key whose painter redraws once the fetch answers.
   * @param {string} path the file.
   * @param {string} side old or new.
   * @returns {Object|string|null} what the file route answered under wholeKey(), "loading" until then, null for none.
   * Only an answer or a 404 is kept: any other failure (the hub restarting, a 5xx, the network) shows null and asks
   * again after WHOLE_RETRY_MS, at most WHOLE_TRIES times, since a kept failure showed "No whole file shipped" for a
   * document the hub held until the page was reloaded.
   */
  function wholeData(source, key, path, side) {
    const cached = wholeKey(source, path, side);
    if (!fileModeView.data.has(cached)) {
      fileModeView.data.set(cached, "loading");
      const paint = () => {
        const painter = fileModeView.painters.get(key);
        if (painter) {
          painter();
        }
      };
      fetch(FileMode.route(source, path, side, false), {cache: "no-store"})
        .then((response) => (response.ok ? response.json() : {missing: response.status === 404}))
        .catch(() => ({missing: false}))
        .then((found) => {
          const failed = !found || Object.hasOwn(found, "missing");
          const tries = (fileModeView.tries.get(cached) || 0) + 1;
          fileModeView.data.set(cached, failed ? null : found);
          if (failed && !found.missing && tries < WHOLE_TRIES) {
            fileModeView.tries.set(cached, tries);
            window.setTimeout(() => {
              fileModeView.data.delete(cached);
              paint();
            }, WHOLE_RETRY_MS);
          }
          paint();
        });
    }
    return fileModeView.data.get(cached);
  }

  const tokenSpans = (line) => line.map(([kind, text]) => (kind ? h("span", {class: `tok-${kind}`}, revealed(text)) : revealed(text)));

  function mdInline(runs) {
    return runs.map((run) => {
      if (run.t === "link") {
        return h("a", {href: run.href, target: "_blank", rel: "noopener noreferrer", title: revealed(run.href)}, revealed(run.v));
      }
      return run.t === "text" ? revealed(run.v) : h({code: "code", strong: "strong", em: "em"}[run.t] || "span", {}, revealed(run.v));
    });
  }

  function mdBlock(block) {
    if (block.type === "heading") {
      return h(`h${Math.min(Math.max(block.level, 1), 6)}`, {}, mdInline(block.inline));
    }
    if (block.type === "list") {
      return h(block.ordered ? "ol" : "ul", {}, block.items.map((item) => h("li", {}, mdInline(item))));
    }
    if (block.type === "code") {
      return h("pre", {class: "md-code"}, h("code", {}, block.lines.map((line, index) => [index ? "\n" : null, tokenSpans(line)])));
    }
    if (block.type === "mermaid") {
      return h("div", {class: "md-mermaid", "data-state": "source"}, h("pre", {}, h("code", {}, revealedLines(block.text))));
    }
    if (block.type === "rule") {
      return h("hr", {});
    }
    if (block.type === "table") {
      return mdTable(block);
    }
    return h(block.type === "quote" ? "blockquote" : "p", {}, mdInline(block.inline));
  }

  /**
   * @param {Object} block a table block of rendering.markdown_blocks(): align, head and rows of inline runs.
   * @returns {HTMLElement} a scrolling .md-table holding the table, each cell aligned by an md-align-* class.
   */
  function mdTable(block) {
    const cell = (tag, runs, index) => h(tag, {class: block.align[index] ? `md-align-${block.align[index]}` : null}, mdInline(runs));
    return h("div", {class: "md-table"}, h("table", {},
      h("thead", {}, h("tr", {}, block.head.map((runs, index) => cell("th", runs, index)))),
      h("tbody", {}, block.rows.map((row) => h("tr", {}, row.map((runs, index) => cell("td", runs, index)))))));
  }

  function fileMarkdown(data) {
    const root = h("div", {class: "md-view"}, data.blocks.map(mdBlock));
    if (FileMode.needsMermaid(data)) {
      drawMermaid(root, data.blocks.filter((block) => block.type === "mermaid").map((block) => block.text));
    }
    return root;
  }

  /**
   * @param {HTMLElement} root a .md-view whose .md-mermaid blocks hold the diagram sources.
   * @param {string[]} sources those sources in order.
   * Loads the Mermaid library on the first diagram only; without it every block keeps its source, marked missing.
   */
  function drawMermaid(root, sources) {
    const blocks = [...root.querySelectorAll(".md-mermaid")];
    blocks.forEach((block, index) => fileModeView.sources.set(block, sources[index]));
    mermaidLibrary().then((mermaid) => blocks.forEach((block) => drawDiagram(mermaid, block)));
  }

  function mermaidLibrary() {
    if (!fileModeView.mermaid) {
      fileModeView.mermaid = loadScript(MERMAID_SCRIPT).then(() => window.mermaid || null).catch(() => null);
      new MutationObserver(redrawMermaid).observe(document.documentElement, {attributes: true, attributeFilter: ["data-mode"]});
    }
    return fileModeView.mermaid;
  }

  function redrawMermaid() {
    mermaidLibrary().then((mermaid) => document.querySelectorAll('.md-mermaid[data-state="drawn"]').forEach((block) => drawDiagram(mermaid, block)));
  }

  /**
   * @param {Object|null} mermaid the loaded library, null when it did not load.
   * @param {HTMLElement} block a .md-mermaid block whose source fileModeView.sources holds.
   * Draws the diagram in the hub's current mode; a diagram that fails keeps its source with the parse error as its
   * tooltip, one already drawn in the current mode stays as it is.
   */
  function drawDiagram(mermaid, block) {
    if (!mermaid) {
      block.dataset.state = "missing";
      FullText.tip(block, "Mermaid is not vendored: the diagram source shows");
      return;
    }
    const mode = document.documentElement.dataset.mode || "light";
    if (block.dataset.state === "drawn" && block.dataset.mode === mode) {
      return;
    }
    if (fileModeView.mode !== mode) {
      mermaid.initialize(FileMode.mermaidConfig(mode));
      fileModeView.mode = mode;
    }
    fileModeView.drawn += 1;
    mermaid.render(`md-mermaid-${fileModeView.drawn}`, fileModeView.sources.get(block))
      .then(({svg}) => {
        block.replaceChildren(restyled(nonced(svg)));
        block.dataset.state = "drawn";
        block.dataset.mode = mode;
        block.removeAttribute("data-tip");
        MermaidPopup.arm(block);
      })
      .catch((error) => {
        block.dataset.state = "failed";
        FullText.tip(block, FileMode.diagramError(error));
      });
  }

  /**
   * @param {Element} drawn a diagram's SVG, not yet in the page.
   * @returns {Element} drawn, its style elements cut to what FileMode.confined() keeps of each rule.
   */
  function restyled(drawn) {
    drawn.querySelectorAll("style").forEach((style) => {
      const sheet = new CSSStyleSheet();
      sheet.replaceSync(style.textContent);
      style.textContent = [...sheet.cssRules].map((rule) => FileMode.confined(drawn.id, rule)).join("\n");
    });
    return drawn;
  }

  /**
   * @param {string} svg the markup Mermaid drew, sanitized under its strict security level.
   * @returns {Node} that SVG adopted into the page: its style elements carry the page nonce and its inline styles move
   * to the CSS object model, so the page's style-src keeps its nonce and needs no unsafe-inline.
   */
  function nonced(svg) {
    const drawn = document.adoptNode(new DOMParser().parseFromString(svg, "image/svg+xml").documentElement);
    drawn.querySelectorAll("style").forEach((sheet) => sheet.setAttribute("nonce", NONCE));
    [drawn, ...drawn.querySelectorAll("[style]")].filter((node) => node.hasAttribute("style")).forEach((node) => {
      const css = node.getAttribute("style");
      node.removeAttribute("style");
      node.style.cssText = css;
    });
    return drawn;
  }
