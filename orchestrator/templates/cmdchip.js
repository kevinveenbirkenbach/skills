const CommandChip = (() => {
  "use strict";
  const SVG = "http://www.w3.org/2000/svg";
  const view = {document: null, box: null, body: null, copy: null, anchor: null, text: ""};

  function glyph(document, name) {
    const svg = document.createElementNS(SVG, "svg");
    svg.setAttribute("class", "bi");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("focusable", "false");
    const use = document.createElementNS(SVG, "use");
    use.setAttribute("href", `#${name}`);
    svg.append(use);
    return svg;
  }

  function relabel(button, name, label) {
    button.replaceChildren(glyph(view.document, name));
    button.setAttribute("aria-label", label);
    button.setAttribute("title", label);
  }

  function control(document, name, label, cls, run) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = `btn small ghost icon-only ${cls}`;
    relabel(button, name, label);
    button.addEventListener("click", run);
    return button;
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(view.text);
      relabel(view.copy, "bi-clipboard-check", "Copied");
    } catch (error) {
      relabel(view.copy, "bi-x-circle", "Copy failed");
    }
  }

  function build(document) {
    view.document = document;
    const box = document.createElement("div");
    box.id = "cmd-highlight";
    box.className = "cmd-highlight";
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-label", "Whole command");
    box.hidden = true;
    const body = document.createElement("pre");
    body.className = "cmd-highlight-body";
    body.tabIndex = -1;
    const bar = document.createElement("div");
    bar.className = "cmd-highlight-bar";
    const copier = control(document, "bi-clipboard", "Copy", "cmd-highlight-copy", copy);
    bar.append(copier, control(document, "bi-x-lg", "Close", "cmd-highlight-close", () => hide(true)));
    box.append(body, bar);
    document.body.append(box);
    Object.assign(view, {box, body, copy: copier});
  }

  const open = () => Boolean(view.box && !view.box.hidden);

  /**
   * @param anchor - the chip clicked.
   * @param text - the whole command as its row holds it: Copy copies it.
   * @param shown - the whole command as the page shows it, hidden characters as markers: the highlight shows it wrapped
   * and selectable beside the chip, inside the window, and takes the focus.
   */
  function show(anchor, text, shown) {
    if (!view.box) {
      return;
    }
    FullText.hide();
    view.anchor = anchor;
    view.text = String(text);
    view.body.replaceChildren(...UrlLinks.nodes(view.document, String(shown)));
    relabel(view.copy, "bi-clipboard", "Copy");
    view.box.style.left = "0px";
    view.box.style.top = "0px";
    view.box.hidden = false;
    const spot = FullText.place(anchor.getBoundingClientRect(), view.box.getBoundingClientRect(), {width: window.innerWidth, height: window.innerHeight});
    view.box.style.left = `${spot.left}px`;
    view.box.style.top = `${spot.top}px`;
    view.body.focus({preventScroll: true});
  }

  /**
   * @param back - hand the focus back to the chip, as after Esc or Close.
   */
  function hide(back) {
    if (!open()) {
      return;
    }
    view.box.hidden = true;
    const anchor = view.anchor;
    view.anchor = null;
    if (back && anchor && anchor.focus) {
      anchor.focus({preventScroll: true});
    }
  }

  /**
   * @param document - the page's document.
   * Builds the one highlight of the hub. Esc closes it alone and goes no further, so a sheet under it stays open; a
   * press outside it or a scroll of the page closes it too.
   */
  function boot(document) {
    build(document);
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && open()) {
        event.stopPropagation();
        event.preventDefault();
        hide(true);
      }
    }, true);
    document.addEventListener("pointerdown", (event) => {
      if (open() && !view.box.contains(event.target) && !(view.anchor && view.anchor.contains(event.target))) {
        hide(false);
      }
    }, true);
    window.addEventListener("scroll", (event) => {
      if (open() && !view.box.contains(event.target)) {
        hide(false);
      }
    }, {capture: true, passive: true});
  }

  return {show, hide, open, boot};
})();
if (typeof module === "object" && module.exports) {
  module.exports = CommandChip;
}
