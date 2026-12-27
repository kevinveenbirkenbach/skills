  /**
   * @param {Object} box a box of rows.
   * @param {FocusEvent} event a focusin inside it.
   * Makes the focused stop the tab stop of its group. In List and content the focus picks its row, unless the box
   * itself moved the focus there after a draw (rowStops()): what the right side shows only changes by the operator.
   */
  function rowFocused(box, event) {
    const stop = event.target.closest("[data-stop]");
    if (stop && stop === event.target) {
      const group = stop.closest("[data-stops]");
      box.at[group.dataset.stops] = stop.dataset.stop;
      group.querySelectorAll('[data-stop][tabindex="0"]').forEach((node) => node.setAttribute("tabindex", "-1"));
      stop.setAttribute("tabindex", "0");
      if (!box.settling && box.frame && box.frame.view === "split" && stop.dataset.row && box.picked !== stop.dataset.row) {
        box.picked = stop.dataset.row;
        box.redraw();
      }
    }
  }

  /**
   * @param {Object} box a box of rows.
   * @param {Object} marked {who, keys} of a mark that is picked or let go.
   * Makes the next draw of the Timeline keep the lane of that mark on its page of lanes, if the page shows it now:
   * the entries of a mark take room from the lanes and give it back, so the lanes are paged anew whenever a mark is
   * picked or let go. A lane on another page stays there, so a page the operator turned to is not undone.
   */
  function rowLaneHeld(box, marked) {
    const shown = [...box.body.querySelectorAll("[data-lane]")].some((lane) => lane.dataset.lane === marked.who);
    box.carried = shown ? marked.keys.find((key) => box.byKey.has(key)) || "" : "";
  }

  /**
   * @param {Object} box a box of rows.
   * @param {string} who the lane of a mark.
   * @param {string[]} keys the keys of the entries the mark stands for.
   * @returns {boolean} whether it is the picked mark: an entry coming in may join a mark, so one common entry is enough.
   */
  const rowMarkPicked = (box, who, keys) => Boolean(box.marked) && box.marked.who === who && keys.some((key) => box.marked.keys.includes(key));

  /**
   * @param {Object} box a box of rows.
   * @param {Element} from the stop of a plain list that holds the focus.
   * @param {number} by 1 for Right, -1 for Left.
   * @param {Function} go (stop) => whether it took the focus.
   * @returns {boolean} whether the key did something, as in a tree: Right opens a closed stop; Left closes an open
   * one, and on a row listed under a group it reaches that group, on the page that holds it.
   */
  function rowFolded(box, from, by, go) {
    const open = from.getAttribute("aria-expanded");
    if (open === (by > 0 ? "false" : "true")) {
      rowAct(box, from);
      return true;
    }
    if (by > 0 || from.getAttribute("aria-level") !== "2") {
      return false;
    }
    const head = () => [...box.body.querySelectorAll("[data-group]")].find((node) => node.dataset.group === box.group);
    if (!head()) {
      box.carried = from.dataset.row;
      from.blur();
      box.redraw();
    }
    return go(head());
  }

  /**
   * @param {Object} box a box of rows.
   * @param {Element} stop a stop of the box: a row, a group or a mark.
   * Does what a click or Enter on it means: a row opens or closes in place, or shows on the right in List and
   * content; a group lists or folds its rows; a mark lists the entries it stands for; a card, which shows its whole
   * entry already, stays as it is, so the focus stays on what was clicked in it.
   */
  function rowAct(box, stop) {
    if (stop.classList.contains("row-card")) {
      return;
    }
    box.at[stop.closest("[data-stops]").dataset.stops] = stop.dataset.stop;
    if (stop.dataset.group !== undefined) {
      box.group = box.group === stop.dataset.group ? null : stop.dataset.group;
      if (box.group !== null) {
        rowGroupSeen(box, box.group);
      }
    } else if (stop.dataset.mark !== undefined) {
      const marked = {who: stop.dataset.who, keys: stop.dataset.mark.split("\u0001")};
      rowLaneHeld(box, marked);
      box.marked = rowMarkPicked(box, marked.who, marked.keys) ? null : marked;
      roomRewind(`${box.words.pager}/marked`);
    } else if (box.frame.view === "split") {
      box.picked = stop.dataset.row;
    } else {
      box.open = box.open === stop.dataset.row ? "" : stop.dataset.row;
      box.reveal = stop.dataset.row;
    }
    box.redraw();
    const again = [...box.body.querySelectorAll("[data-stop]")].find((node) => node.dataset.stop === stop.dataset.stop);
    if (again) {
      again.focus({preventScroll: true});
    }
  }

  function rowClick(box, event) {
    const stop = event.target.closest("[data-stop]");
    const control = event.target.closest(ROW_CONTROLS);
    const picked = window.getSelection();
    if (!stop || (control && control !== stop && stop.contains(control)) || event.target.closest(".row-whole") || (!picked.isCollapsed && stop.contains(picked.anchorNode))) {
      return;
    }
    rowAct(box, stop);
  }

  /**
   * @param {Element} from a stop.
   * @param {number} by 1 for the next page, -1 for the one before.
   * @returns {Element|null} the column of the stop after its own pager turned, null without such a page.
   */
  function rowLaneTurned(from, by) {
    const lane = from.closest(".rows-column");
    const button = lane ? lane.querySelector(`.leaf-pager-turn[aria-label="${by > 0 ? "Next page" : "Previous page"}"]:not(:disabled)`) : null;
    if (button) {
      button.click();
    }
    return button ? lane : null;
  }

  /**
   * @param {Object} box a box of rows.
   * @param {Element} from the stop that holds the focus.
   * @param {string} key an arrow key, Home, End, PageUp or PageDown.
   * @returns {boolean} whether the key moved. In a plain list up and down step through the stops and turn the page at
   * its ends, right opens a stop and left closes it (rowFolded()). Where stops stand in lanes (the columns of Cards and Columns), up and down step
   * along the lane, then turn its own pager or go on in the lane beside it, and left and right reach the lane
   * beside. On the Timeline left and right step along the marks of a lane, up and down reach the nearest mark of the
   * lane above or below. Home and End reach the ends of the lane, PageUp and PageDown turn the page.
   */
  function rowMove(box, from, key) {
    const group = from.closest("[data-stops]");
    const stops = [...group.querySelectorAll("[data-stop]")];
    const laneOf = (node) => {
      const lane = node.closest("[data-lane]");
      return lane && group.contains(lane) ? lane.dataset.lane : null;
    };
    const lanes = [...new Set(stops.map(laneOf))];
    const own = stops.filter((node) => laneOf(node) === laneOf(from));
    const beside = (by) => stops.filter((node) => laneOf(node) === lanes[lanes.indexOf(laneOf(from)) + by]);
    const paged = group.dataset.stops === "main" ? box.paged : null;
    const go = (next) => {
      if (next) {
        next.focus({preventScroll: true});
      }
      return Boolean(next);
    };
    const ends = (list, by) => (by > 0 ? list[0] : list[list.length - 1]);
    const turn = (by) => {
      if (!paged || paged.page + by < 0 || paged.page + by >= paged.pages) {
        return false;
      }
      paged.open(paged.page + by);
      return go(ends([...box.body.querySelectorAll('[data-stops="main"] [data-stop]')], by));
    };
    const laneTurn = (by) => {
      const lane = rowLaneTurned(from, by);
      return Boolean(lane) && go(ends([...lane.querySelectorAll("[data-stop]")], by));
    };
    const by = {ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1}[key];
    const along = key === "ArrowDown" || key === "ArrowUp";
    if (!by) {
      return {Home: () => go(own[0]), End: () => go(own[own.length - 1]), PageDown: () => turn(1), PageUp: () => turn(-1)}[key]();
    }
    if (box.frame.view === "timeline" && paged) {
      const left = from.getBoundingClientRect().left;
      const near = (list) => [...list].sort((one, two) => Math.abs(one.getBoundingClientRect().left - left) - Math.abs(two.getBoundingClientRect().left - left))[0];
      return along ? go(near(beside(by))) || turn(by) : go(own[own.indexOf(from) + by]);
    }
    if (laneOf(from) === null) {
      return along ? go(stops[stops.indexOf(from) + by]) || turn(by) : rowFolded(box, from, by, go);
    }
    if (along) {
      return go(own[own.indexOf(from) + by]) || laneTurn(by) || (box.frame.view === "cards" && go(ends(beside(by), by))) || (box.frame.view === "cards" && turn(by));
    }
    const next = beside(by);
    return go(next[Math.min(own.indexOf(from), next.length - 1)]) || turn(by);
  }

  /**
   * @param {Object} box a box of rows.
   * @param {KeyboardEvent} event a keydown inside it.
   * The keyboard alone does what the pointer does: the arrows, Home, End, PageUp and PageDown move (rowMove()), Enter
   * and Space act on the stop (rowAct()), and Escape closes the open row from anywhere inside it and gives it the focus.
   */
  function rowKey(box, event) {
    const stop = event.target.closest("[data-stop]");
    if (!stop || event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) {
      return;
    }
    if (event.key === "Escape") {
      if (event.target.closest("input, textarea, select, [contenteditable], details[open]")) {
        return;
      }
      const row = stop.dataset.row;
      const shut = box.open && box.open === row ? "open" : box.marked && (stop.closest('[data-stops="marked"]') || stop.getAttribute("aria-pressed") === "true") ? "marked" : "";
      if (shut) {
        event.preventDefault();
        if (shut === "marked") {
          rowLaneHeld(box, box.marked);
        }
        box[shut] = shut === "open" ? "" : null;
        box.reveal = shut === "open" ? row : "";
        box.redraw();
        const again = shut === "open" ? [...box.body.querySelectorAll("[data-row]")].find((node) => node.dataset.row === row) : box.body.querySelector('[data-stops="main"] [tabindex="0"]');
        if (again) {
          again.focus({preventScroll: true});
        }
      }
      return;
    }
    if (event.target !== stop) {
      return;
    }
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      rowAct(box, stop);
    } else if (["ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight", "Home", "End", "PageDown", "PageUp"].includes(event.key) && !event.shiftKey) {
      rowMove(box, stop, event.key);
      event.preventDefault();
    }
  }
