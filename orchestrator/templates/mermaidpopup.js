const MermaidPopup = (() => {
  "use strict";
  const ENLARGE = 1.4;
  const OPEN_LABEL = "Open the diagram in a popup";

  /**
   * @param {string|null} viewBox the drawn SVG's viewBox attribute, "min-x min-y width height".
   * @returns {string} the CSS width the popup copy gets, the diagram's own width enlarged by ENLARGE; "" without a usable
   * viewBox, so the copy keeps its natural size.
   */
  function widthOf(viewBox) {
    const width = Number((viewBox || "").trim().split(/[\s,]+/)[2]);
    return width > 0 ? `${Math.round(width * ENLARGE)}px` : "";
  }

  /**
   * @param {HTMLElement} block a .md-mermaid block.
   * Opens its drawn diagram as a copy in a wide sheet, enlarged and scrolling inside the sheet; Esc, the close button
   * and a click on the backdrop close it as for every sheet. A block that is not drawn opens nothing.
   */
  function open(block) {
    const svg = block.dataset.state === "drawn" ? block.querySelector("svg") : null;
    if (!svg) {
      return;
    }
    const copy = svg.cloneNode(true);
    copy.style.maxWidth = "none";
    copy.style.width = widthOf(svg.getAttribute("viewBox"));
    openSheet("Diagram", [h("div", {class: "md-zoom", tabindex: "0", "aria-label": "Diagram, scrolls when larger than the window"}, copy)], true);
  }

  /**
   * @param {HTMLElement} block a .md-mermaid block whose diagram was just drawn.
   * Makes it a button that opens the diagram in a popup: a click, Enter or Space; its listeners are added once, its
   * tooltip on every call because a redraw clears it.
   */
  function arm(block) {
    block.setAttribute("role", "button");
    block.setAttribute("tabindex", "0");
    block.setAttribute("aria-label", OPEN_LABEL);
    FullText.tip(block, "Click to enlarge the diagram");
    if (block.dataset.zoom === "armed") {
      return;
    }
    block.dataset.zoom = "armed";
    block.addEventListener("click", () => open(block));
    block.addEventListener("keydown", (event) => {
      if (event.target === block && (event.key === "Enter" || event.key === " ")) {
        event.preventDefault();
        open(block);
      }
    });
  }

  return {arm};
})();
