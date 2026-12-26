const PageBar = (() => {
  "use strict";
  const TOOLS = "tools";
  const HIDDEN = "hidden";
  const PARTS = [TOOLS, HIDDEN];
  const drawn = {page: "", parts: new Map()};
  const slots = new Map();

  function known(part) {
    if (!PARTS.includes(part)) {
      throw new Error(`a page bar part must be ${PARTS.join(" or ")}, not ${part}`);
    }
  }

  /**
   * @param {string} part TOOLS, the left part of the bottom bar that holds the page's sub toolbar, or HIDDEN, the
   * hidden-cards control at the right end of the header.
   * @param {Element} slot the frame element that shows the part.
   */
  function attach(part, slot) {
    known(part);
    slots.set(part, slot);
  }

  /**
   * @param {string} page the screen render() draws now, such as "tasks" or "match"; what the screen drawn before
   * registered is dropped.
   */
  function begin(page) {
    drawn.page = page;
    drawn.parts = new Map();
  }

  function claim(part, page, node) {
    known(part);
    if (page !== drawn.page || !node) {
      return node || null;
    }
    drawn.parts.set(part, node);
    return null;
  }

  /**
   * @param {string} page the screen that owns node.
   * @param {Element|null} node its sub toolbar, such as the boxHead() of the Stream views.
   * @returns {Element|null} null while page is the screen being drawn: the bottom bar shows node and the page
   * container leaves it out; else node, for a caller that embeds the screen, such as a Home tile, to keep.
   */
  const tools = (page, node) => claim(TOOLS, page, node);

  /**
   * @param {string} page the screen that owns node.
   * @param {Element|null} node its hidden-cards control, such as the Match "N hidden" pill, or its view controls in
   * the header, such as the Harbour island's cameras and zoom.
   * @returns {Element|null} as tools(), for the header slot next to the page funnel.
   */
  const hidden = (page, node) => claim(HIDDEN, page, node);

  // Exception: a slot already holding exactly its node is not touched, so a focused field in it keeps the focus.
  function show() {
    for (const [part, slot] of slots) {
      const node = drawn.parts.get(part) || null;
      const kept = node ? slot.childNodes.length === 1 && slot.firstChild === node : !slot.childNodes.length;
      if (!kept) {
        slot.replaceChildren(...(node ? [node] : []));
      }
      slot.toggleAttribute("data-empty", !node);
    }
  }

  /**
   * @param {string} part TOOLS or HIDDEN.
   * @returns {Element|null} the node the drawn page registered for part.
   */
  function of(part) {
    known(part);
    return drawn.parts.get(part) || null;
  }

  /**
   * @param {Array} nodes the parts of a bottom bar band in their order, such as the fields of the status strip or the
   * tools of the page toolbar.
   * @param {() => boolean} overflows whether the band has no room for the parts it still shows.
   * @param {(node: *, folded: number) => void} fold moves one part out of the band into its "+N" control; folded counts
   * the parts folded so far, this one included.
   * @param {number} keep how many leading parts never fold.
   * @returns {number} how many trailing parts folded, the last one first, until the band had room or only keep were left.
   */
  function foldTail(nodes, overflows, fold, keep) {
    let folded = 0;
    while (nodes.length - folded > keep && overflows()) {
      folded += 1;
      fold(nodes[nodes.length - folded], folded);
    }
    return folded;
  }

  return {TOOLS, HIDDEN, attach, begin, tools, hidden, show, of, foldTail};
})();
if (typeof module === "object" && module.exports) {
  module.exports = PageBar;
}
