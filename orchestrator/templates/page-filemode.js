  const MERMAID_SCRIPT = "/vendor/mermaid.min.js";
  const fileModeView = {views: new Map(), data: new Map(), painters: new Map(), mermaid: null};

  /**
   * @param {Object} card a Match card or an inbox item, as FileMode.sourceOf() takes it.
   * @param {Object} file its diff entry.
   * @param {Node} diffNode what Diff shows of the file.
   * @returns {Node} diffNode alone when File cannot show the file (no whole files kept, binary or withheld), else a
   * .file-mode with the Diff and File buttons, in File the Old and New switch, and what the active mode shows.
   */
  function fileModes(card, file, diffNode) {
    const source = FileMode.sourceOf(card);
    if (!source || !FileMode.fileable(file)) {
      return diffNode;
    }
    const key = `${source.kind}:${source.id}:${file.path}`;
    const root = h("div", {class: "file-mode"});
    const paint = () => {
      const view = FileMode.viewOf(fileModeView.views, key, file);
      root.dataset.mode = view.mode;
      root.dataset.side = view.side;
      root.replaceChildren(fileModeBar(key, file, view, paint), view.mode === "diff" ? diffNode : fileWhole(source, key, file, view));
    };
    fileModeView.painters.set(key, paint);
    paint();
    return root;
  }

  function fileModeBar(key, file, view, paint) {
    const pick = (change) => (event) => {
      event.preventDefault();
      event.stopPropagation();
      FileMode.changed(fileModeView.views, key, file, change);
      paint();
    };
    const toggle = (pressed, label, hint, change) => h("button", {type: "button", class: `btn small ${pressed ? "soft" : "ghost"}`, "aria-pressed": String(pressed), ...named(label, hint), on: {click: pick(change)}}, label);
    const sides = FileMode.sidesOf(file);
    return h("div", {class: "file-modes", role: "group", "aria-label": `View of ${revealed(file.path)}`},
      toggle(view.mode === "diff", "Diff", "Diff: the changed lines", {mode: "diff"}),
      toggle(view.mode === "file", "File", "File: the whole file, highlighted or rendered", {mode: "file"}),
      view.mode === "file" && sides.length > 1 ? h("span", {class: "file-sides", role: "group", "aria-label": "Version"},
        toggle(view.side === "old", "Old", "Old: the whole file before the change", {side: "old"}),
        toggle(view.side === "new", "New", "New: the whole file after the change", {side: "new"})) : null);
  }

  /**
   * @param {Object} source FileMode.sourceOf() of the card.
   * @param {string} key the file key fileModes() paints under.
   * @param {Object} file its diff entry.
   * @param {Object} view FileMode.viewOf().
   * @returns {Node} the whole file of that side: highlighted rows, rendered Markdown or the sandboxed frame of an .html
   * file; fetched once per route, the first File click being the first request.
   */
  function fileWhole(source, key, file, view) {
    const src = FileMode.route(source, file.path, view.side, false);
    if (!fileModeView.data.has(src)) {
      fileModeView.data.set(src, "loading");
      fetch(src, {cache: "no-store"})
        .then((response) => (response.ok ? response.json() : null))
        .catch(() => null)
        .then((found) => {
          fileModeView.data.set(src, found);
          fileModeView.painters.get(key)();
        });
    }
    const data = fileModeView.data.get(src);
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
    return h(block.type === "quote" ? "blockquote" : "p", {}, mdInline(block.inline));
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
    if (!fileModeView.mermaid) {
      fileModeView.mermaid = loadScript(MERMAID_SCRIPT).then(() => window.mermaid || null).catch(() => null);
    }
    fileModeView.mermaid.then((mermaid) => {
      [...root.querySelectorAll(".md-mermaid")].forEach((block, index) => {
        if (!mermaid) {
          block.dataset.state = "missing";
          block.title = "Mermaid is not vendored: the diagram source shows";
          return;
        }
        mermaid.initialize({startOnLoad: false, securityLevel: "strict"});
        mermaid.render(`md-mermaid-${Date.now()}-${index}`, sources[index])
          .then(({svg}) => {
            const drawn = new DOMParser().parseFromString(svg, "image/svg+xml").documentElement;
            block.replaceChildren(document.importNode(drawn, true));
            block.dataset.state = "drawn";
          })
          .catch(() => {
            block.dataset.state = "failed";
          });
      });
    });
  }
