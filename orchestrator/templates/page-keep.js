  /**
   * @param {string} now what a field holds once its message is sent.
   * @param {string} sent what it held as the message left.
   * @returns {string} the words typed meanwhile: what follows the sent ones, or the whole field once those changed.
   */
  const unsent = (now, sent) => (now.startsWith(sent) ? now.slice(sent.length) : now);

  /**
   * @param {Element} root where to look.
   * @param {Element} control a button, a link or a field.
   * @returns {Element[]} the elements of its kind and name in root, control among them while root holds it.
   */
  function twinsOf(root, control) {
    const words = (node) => node.getAttribute("aria-controls") || node.getAttribute("aria-label") || node.textContent;
    return [...root.querySelectorAll(control.tagName)].filter((node) => words(node) === words(control));
  }

  /**
   * @param {Element} node a control or an item.
   * @returns {boolean} whether it took the focus, given without scrolling.
   */
  function focusStill(node) {
    node.focus({preventScroll: true});
    return document.activeElement === node;
  }

  /**
   * @param {Element} box a container.
   * @param {Node} node a node in it.
   * @returns {Element|null} the keyed item of box that holds node.
   */
  function itemAround(box, node) {
    const near = (node instanceof Element ? node : node.parentElement).closest(SWAP_KEYED);
    return near && near !== box && box.contains(near) ? near : null;
  }

  /**
   * @param {Element} box a container whose children were replaced.
   * @param {Element} item a keyed item it held before.
   * @returns {Element|undefined} the item of the same swapKey() it holds now.
   */
  const itemAgain = (box, item) => [...box.querySelectorAll(item.tagName)].find((node) => node.matches(SWAP_KEYED) && swapKey(node) === swapKey(item));

  /**
   * @param {Element} box a container whose children are replaced.
   * @param {Element} held the control in it that has the focus.
   * @returns {Function} () => what stands for held once the children are replaced: the item of the same swapKey(), and the
   * control found by its place among twinsOf() it in that item, or in box outside any item; the control comes first.
   */
  function seatOf(box, held) {
    const item = itemAround(box, held);
    const place = twinsOf(item || box, held).indexOf(held);
    return () => {
      const next = item ? itemAgain(box, item) : null;
      const root = item ? next : box;
      return [root && held !== item ? twinsOf(root, held)[place] : null, next].filter(Boolean);
    };
  }

  /**
   * @param {Element} box a container whose children swap() replaces.
   * @param {Function} swap puts the new children in.
   * Gives the focus back without scrolling to the control that had it, else to its item (seatOf()), and opens the menu
   * it was in when that was open. A focus outside box stays.
   */
  function keepFocus(box, swap) {
    const held = document.activeElement;
    if (!held || held === box || !box.contains(held)) {
      swap();
      return;
    }
    const seats = seatOf(box, held);
    const fold = held.closest("details");
    const read = fold !== null && fold.open;
    swap();
    const [first, ...others] = seats();
    const menu = read && first ? first.closest("details") : null;
    if (menu) {
      menu.open = true;
    }
    [first, ...others].filter(Boolean).some(focusStill);
  }

  /**
   * @param {Element} box a container.
   * @returns {string} the words the operator marked in it, "" without a mark that starts, ends and shows there and for
   * words marked in a text field, which keepTyping() keeps.
   */
  function markedWords(box) {
    const mark = window.getSelection();
    const typing = document.activeElement && document.activeElement.matches("input, textarea");
    return mark && !typing && box.contains(mark.anchorNode) && box.contains(mark.focusNode) ? String(mark) : "";
  }

  /**
   * @param {Element} box a container whose children are replaced.
   * @param {Node} node where a mark in it starts or ends.
   * @param {number} offset the place in node.
   * @returns {Function} () => [node, offset] of that place once the children are replaced, reached by the same steps
   * down from the item around it; null when the item is gone or ends before it.
   */
  function markEnd(box, node, offset) {
    const item = itemAround(box, node);
    const steps = [];
    for (let at = node; at !== (item || box); at = at.parentNode) {
      steps.unshift([...at.parentNode.childNodes].indexOf(at));
    }
    return () => {
      const found = steps.reduce((at, step) => at && at.childNodes[step], item ? itemAgain(box, item) : box);
      return found && offset <= (found instanceof Element ? found.childNodes.length : found.length) ? [found, offset] : null;
    };
  }

  /**
   * @param {Element} box a container whose children swap() replaces.
   * @param {Function} swap puts the new children in.
   * Marks the words again that the operator had marked in box, as long as the same item still shows them at the same
   * place, so a redraw never takes a mark away before its comment or its copy (165).
   */
  function keepMark(box, swap) {
    const words = markedWords(box);
    const mark = window.getSelection();
    const ends = words ? [markEnd(box, mark.anchorNode, mark.anchorOffset), markEnd(box, mark.focusNode, mark.focusOffset)] : [];
    swap();
    const [from, to] = ends.map((end) => end());
    if (from && to) {
      mark.setBaseAndExtent(...from, ...to);
      if (String(mark) !== words) {
        mark.removeAllRanges();
      }
    }
  }
