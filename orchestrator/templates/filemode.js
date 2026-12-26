const FileMode = (() => {
  "use strict";
  const WITHHELD = "content withheld";
  const START = {mode: "diff", side: "new"};

  /**
   * @param {Object} file a diff entry {path, status, note}.
   * @returns {boolean} whether File can show it: no binary and no withheld file, whose text never leaves the client.
   */
  const fileable = (file) => file.status !== "B" && file.note !== WITHHELD;

  /**
   * @param {Object} file a diff entry.
   * @returns {string[]} the sides it has: new and old for a change, new for an added file, old for a deleted one.
   */
  const sidesOf = (file) => (file.status === "A" ? ["new"] : file.status === "D" ? ["old"] : ["new", "old"]);

  /**
   * @param {Map} views the mode per file key.
   * @param {string} key the item key and the path.
   * @param {Object} file its diff entry.
   * @returns {Object} {mode, side}: Diff and the new side until changed, the side clamped to sidesOf().
   */
  function viewOf(views, key, file) {
    const view = views.get(key) || START;
    const sides = sidesOf(file);
    return {mode: fileable(file) ? view.mode : "diff", side: sides.includes(view.side) ? view.side : sides[0]};
  }

  /**
   * @param {Map} views the mode per file key, changed in place.
   * @param {string} key the item key and the path.
   * @param {Object} file its diff entry.
   * @param {Object} change {mode} or {side}.
   * @returns {Object} the new viewOf().
   */
  function changed(views, key, file, change) {
    views.set(key, {...viewOf(views, key, file), ...change});
    return viewOf(views, key, file);
  }

  /**
   * @param {Object} card a Match card or an inbox item.
   * @returns {Object|null} {kind, id} of the whole files the hub keeps for it: review for a commit card, ask for an ask,
   * decision for a decision's documents (210); null for any other, an operator row's decision card included.
   */
  function sourceOf(card) {
    const decision = card.kind === "decision" && card.entry !== "operator";
    const kind = card.kind === "commit" || card.kind === "review" ? "review" : card.kind === "ask" ? "ask" : decision ? "decision" : "";
    const id = card.kind === "commit" ? card.ref : card.ref || card.id;
    return kind && /^[0-9a-f]{16}$/.test(String(id)) ? {kind, id: String(id)} : null;
  }

  /**
   * @param {Object} source sourceOf().
   * @param {string} path the file.
   * @param {string} side old or new.
   * @param {boolean} frame the sandboxed frame of an .html file instead of the rendered data.
   * @returns {string} the route.
   */
  const route = (source, path, side, frame) => `/api/files/${source.kind}/${source.id}${frame ? "/frame" : ""}?path=${encodeURIComponent(path)}&side=${side}`;

  /**
   * @param {Object} data what the file route answered.
   * @returns {boolean} whether drawing it needs the Mermaid library: a Markdown file holding a diagram.
   */
  const needsMermaid = (data) => Boolean(data) && data.render === "markdown" && data.mermaid === true;

  const SECURE = ["secure", "securityLevel", "startOnLoad", "maxTextSize", "suppressErrorRendering", "maxEdges", "htmlLabels", "themeCSS", "fontFamily", "altFontFamily"];
  const OWN_STYLES = ["font-family", "font-size", "fill"];

  /**
   * @param {string} id the id of a diagram's SVG.
   * @param {Object} rule a CSSRule of a style element inside it.
   * @returns {string} what of the rule stays: a plain rule for parts inside the SVG as it is, one for the SVG itself with
   * its OWN_STYLES only, and "" for every other rule, so the text of a diagram styles nothing of the page around it.
   */
  const confined = (id, rule) => {
    const parts = rule.type === 1 && rule.cssRules.length === 0 ? rule.selectorText.split(",").map((part) => part.trim()) : [];
    if (parts.length === 0 || parts.some((part) => /[+~]/.test(part))) {
      return "";
    }
    if (parts.every((part) => part.startsWith(`#${id} `))) {
      return rule.cssText;
    }
    const own = OWN_STYLES.filter((name) => rule.style.getPropertyValue(name)).map((name) => `${name}: ${rule.style.getPropertyValue(name)};`);
    return parts.every((part) => part === `#${id}`) ? `#${id} { ${own.join(" ")} }` : "";
  };

  /**
   * @param {string} mode the hub's colour mode, dark or light (document.documentElement.dataset.mode).
   * @returns {Object} the Mermaid configuration (260): strict security level, so no HTML label and no click handler,
   * the dark theme in dark mode and the default one otherwise, no error diagram drawn into the page, and no directive
   * of the diagram's own that sets a SECURE key.
   */
  const mermaidConfig = (mode) => ({
    startOnLoad: false,
    securityLevel: "strict",
    theme: mode === "dark" ? "dark" : "default",
    htmlLabels: false,
    flowchart: {htmlLabels: false},
    suppressErrorRendering: true,
    secure: SECURE,
  });

  /**
   * @param {*} error what Mermaid rejected a render with.
   * @returns {string} the parse error a failed diagram carries as its tooltip, "Diagram error" when it says nothing.
   */
  const diagramError = (error) => String((error && (error.message || error.str)) || error || "").trim() || "Diagram error";

  /**
   * @param {string} src the frame route.
   * @param {string} path the file, for the frame title.
   * @returns {Object} the iframe attributes: an empty sandbox, so no script runs, no same origin and no form or popup.
   */
  const frameAttrs = (src, path) => ({class: "file-frame", sandbox: "", src, referrerpolicy: "no-referrer", title: `Rendered: ${path}`});

  return {WITHHELD, fileable, sidesOf, viewOf, changed, sourceOf, route, needsMermaid, confined, mermaidConfig, diagramError, frameAttrs};
})();
if (typeof module === "object" && module.exports) {
  module.exports = FileMode;
}
