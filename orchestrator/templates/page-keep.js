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
   * @param {Element} box a container whose children are replaced.
   * @param {Element} held the control in it that has the focus.
   * @returns {Function} () => what stands for held once the children are replaced: the item of the same swapKey(), and the
   * control found by its place among twinsOf() it in that item, or in box outside any item; the control comes first.
   */
  function seatOf(box, held) {
    const near = held.closest(SWAP_KEYED);
    const item = near && near !== box && box.contains(near) ? near : null;
    const place = twinsOf(item || box, held).indexOf(held);
    return () => {
      const next = item ? [...box.querySelectorAll(item.tagName)].find((node) => node.matches(SWAP_KEYED) && swapKey(node) === swapKey(item)) : null;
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
