  const ROOM_TRIES = 8;
  const ROOM_FIT = 0.5;
  const ROOM_SAMPLE = 12;
  const leafRooms = {};

  /**
   * @param {Object} kept a list's leafRooms entry.
   * @param {Element} box the element the list fills.
   * Redraws the list once the box takes another size than its last draw saw, as after a window resize, a banner in
   * the top bar or a foot that opens; a size the draw already saw redraws nothing.
   */
  function watchRoom(kept, box) {
    if (kept.box === box) {
      return;
    }
    if (kept.watch) {
      kept.watch.disconnect();
    }
    kept.box = box;
    kept.watch = new ResizeObserver(() => {
      window.cancelAnimationFrame(kept.frame);
      kept.frame = window.requestAnimationFrame(() => {
        const {width, height} = box.getBoundingClientRect();
        if (box.isConnected && (Math.abs(width - kept.width) > ROOM_FIT || Math.abs(height - kept.height) > ROOM_FIT)) {
          kept.redraw();
        }
      });
    });
    kept.watch.observe(box);
  }

  /**
   * @param {Object} kept a list's leafRooms entry.
   * @param {Map<Element, string>} shown the entries in its boxes and the id each one is measured under.
   * Redraws the list once a shown entry takes another height than its page was packed with, as after a code box in it
   * opens or a field in it grows, so the page ends where the height ends again and nothing of the entry is cut off
   * (roomLeft()).
   */
  function watchRows(kept, shown) {
    if (!kept.sizes) {
      kept.sizes = new ResizeObserver(() => {
        window.cancelAnimationFrame(kept.sized);
        kept.sized = window.requestAnimationFrame(() => {
          if ([...kept.shown].some(([node, id]) => node.isConnected && Math.abs(node.getBoundingClientRect().height - kept.heights.get(id)) > ROOM_FIT)) {
            kept.redraw();
          }
        });
      });
    }
    [...kept.shown.keys()].filter((node) => !shown.has(node)).forEach((node) => kept.sizes.unobserve(node));
    [...shown.keys()].filter((node) => !kept.shown.has(node)).forEach((node) => kept.sizes.observe(node));
    kept.shown = shown;
  }

  const ROOM_TOP = {keys: [], away: false, first: 0, turned: false};

  /**
   * @param {string} key a list of roomPage().
   * Lets every entry of its next draw take the height it needs, whatever room was left from it on (roomLeft()).
   */
  function roomFree(key) {
    leafRooms[key].rooms = new Map();
  }

  /**
   * @param {string} key a list of roomPage().
   * Turns it back to its first page for its next draw.
   */
  function roomRewind(key) {
    if (leafRooms[key]) {
      Object.assign(leafRooms[key], ROOM_TOP);
      roomFree(key);
    }
  }

  /**
   * @param {Object} kept a place as RowViews.place() reads it, turned included: true from a turn of the pager to the draw it caused.
   * @param {string[]} keys the key of every entry, in order.
   * @param {number[][][]} pages RowViews.pages() of them.
   * @param {number} at the index of the page to turn to; one past an end takes the page at that end.
   */
  function roomTurn(kept, keys, pages, at) {
    const [first] = RowViews.span(pages[Math.min(Math.max(at, 0), pages.length - 1)]);
    Object.assign(kept, {keys: [keys[first]], away: first > 0, first, turned: true});
  }

  /**
   * @param {Element} foot the element that holds a pager and what stands beside it.
   * @param {Function} fill () => the nodes it shall hold now; it may move a node the foot holds already.
   * @param {Element|null} rest where the focus goes when nothing in the foot can take it.
   * Replaces what the foot holds without dropping the focus: a control that stays keeps it, a turn that was built anew
   * gives it to the turn of its name, a turn that is gone or switched off to the other one, else to rest.
   */
  function footFilled(foot, fill, rest) {
    const held = foot.contains(document.activeElement) ? document.activeElement : null;
    foot.replaceChildren(...fill());
    if (!held) {
      return;
    }
    const turns = [...foot.querySelectorAll(".leaf-pager-turn:not(:disabled)")];
    const again = foot.contains(held) && !held.disabled && !held.hidden ? held : turns.find((node) => node.getAttribute("aria-label") === held.getAttribute("aria-label")) || turns[0] || rest;
    if (again) {
      again.focus({preventScroll: true});
    }
  }

  /**
   * @param {string} key the paged list.
   * @param {number} page the shown page's index.
   * @param {number} pages how many pages the list takes.
   * @param {Function} open (index) => turns to that page.
   * @returns {Element} the ◀ n/m ▶ pager of pagedRows().
   */
  function roomPager(key, page, pages, open) {
    const turn = (step, label, glyph, off) => h("button", {type: "button", class: "btn small ghost leaf-pager-turn", "aria-label": label, "data-tip": label, disabled: off, on: {click: () => open(page + step)}}, glyph);
    return h("div", {class: "leaf-pager", role: "group", "aria-label": "Pages", "data-pager": key},
      turn(-1, "Previous page", "◀", page === 0), h("span", {class: "leaf-pager-at", "aria-live": "polite"}, `${page + 1}/${pages}`), turn(1, "Next page", "▶", page === pages - 1));
  }

  /**
   * @param {Element} parent a list.
   * @param {Element[]} nodes the children it shall hold, in order.
   * Removes and inserts only what differs, so an entry that stays keeps its focus, its caret and its scroll offset.
   */
  function syncRows(parent, nodes) {
    const kept = new Set(nodes);
    [...parent.children].filter((child) => !kept.has(child)).forEach((child) => child.remove());
    nodes.forEach((node, at) => {
      if (parent.children[at] !== node) {
        parent.insertBefore(node, parent.children[at] || null);
      }
    });
  }

  /**
   * @param {Object} spec roomPage()'s spec.
   * @returns {Object} its leafRooms entry with the size its boxes have now; another width drops the measured heights, and
   * another size or a turn of the pager the rooms of roomLeft().
   */
  function roomKept(spec) {
    const kept = leafRooms[spec.key] || (leafRooms[spec.key] = {...ROOM_TOP, heights: new Map(), width: 0, height: 0, box: null, watch: null, frame: 0, sizes: null, sized: 0, shown: new Map(), rooms: new Map(), redraw: spec.redraw});
    kept.redraw = spec.redraw;
    watchRoom(kept, spec.boxes[0]);
    const {width, height} = spec.boxes[0].getBoundingClientRect();
    if (Math.abs(width - kept.width) > ROOM_FIT) {
      kept.heights.clear();
    }
    if (kept.turned || Math.abs(width - kept.width) > ROOM_FIT || Math.abs(height - kept.height) > ROOM_FIT) {
      kept.rooms = new Map();
    }
    return Object.assign(kept, {width, height});
  }

  /**
   * @param {Object} kept a list's leafRooms entry whose boxes are filled.
   * @returns {Map<string, number>} the room each shown entry may take in the next draw: from its top to the end of its
   * box. An entry that grows while it is shown scrolls inside that room, so it neither moves nor turns the page.
   */
  const roomLeft = (kept) => new Map([...kept.shown].map(([node, id]) => [id, kept.height - (node.getBoundingClientRect().top - node.parentElement.getBoundingClientRect().top)]));

  /**
   * @param {Object} kept a list's leafRooms entry before its boxes are filled anew.
   * Leaves the entries above the one under the pointer no room to grow, so that one stays under the pointer.
   */
  function roomStill(kept) {
    const shown = [...kept.shown];
    const under = shown.findIndex(([node]) => node.matches(":hover"));
    shown.slice(0, Math.max(under, 0)).filter(([node, id]) => node.parentElement === shown[under][0].parentElement && kept.rooms.has(id)).forEach(([, id]) => kept.rooms.set(id, kept.heights.get(id)));
  }

  const roomOf = (kept, id) => (kept.rooms.has(id) ? kept.rooms.get(id) : kept.height);

  /**
   * @param {Object} kept a list's leafRooms entry.
   * @param {Element} node an entry of the list.
   * @param {string} id what it is measured under.
   * @returns {Element} the entry with --room, the height it may take. It is set before the boxes are filled: set
   * between two measurements it would lay the page out once per entry.
   */
  function roomGiven(kept, node, id) {
    node.style.setProperty("--room", `${roomOf(kept, id)}px`);
    return node;
  }

  /**
   * @param {Object} kept a list's leafRooms entry.
   * @param {Element} node a roomGiven() entry in one of its boxes.
   * @param {string} id what it is measured under.
   * @returns {number} its height; one that needs more than its --room gets data-tall.
   */
  function roomTall(kept, node, id) {
    node.toggleAttribute("data-tall", node.scrollHeight + node.offsetHeight - node.clientHeight > roomOf(kept, id) + ROOM_FIT);
    return node.getBoundingClientRect().height;
  }

  /**
   * @param {Object} kept a list's leafRooms entry.
   * @param {Object} spec roomPage()'s spec.
   * @param {string[]} ids spec.idOf() of every entry.
   * @param {number} at the index of the entry the page is about.
   * Drops the heights of entries that are gone once they outnumber the list, and measures ROOM_SAMPLE entries of a
   * list without any.
   */
  function roomMeasured(kept, spec, ids, at) {
    if (kept.heights.size > 2 * spec.count + 64) {
      const live = new Set(ids);
      [...kept.heights.keys()].filter((id) => !live.has(id)).forEach((id) => kept.heights.delete(id));
    }
    if (!kept.heights.size) {
      const stride = Math.max(1, Math.floor(spec.count / ROOM_SAMPLE));
      const picks = [...new Set([at, ...Array.from({length: Math.min(ROOM_SAMPLE, spec.count)}, (_, step) => step * stride)])];
      const sample = picks.map((pick) => roomGiven(kept, spec.node(pick), ids[pick]));
      syncRows(spec.boxes[0], sample);
      sample.forEach((node, one) => kept.heights.set(ids[picks[one]], roomTall(kept, node, ids[picks[one]])));
    }
  }

  /**
   * @param {Object} kept a list's leafRooms entry.
   * @param {Object} spec roomPage()'s spec.
   * @param {string[]} ids spec.idOf() of every entry.
   * @param {number[][]} columns the page to show, as RowViews.pages() gives it.
   * @returns {Object} {shown, moved}: shown is watchRows()'s map of the entries now in the boxes, moved whether one of
   * them took another height than the page was packed with.
   */
  function roomFilled(kept, spec, ids, columns) {
    const shown = new Map();
    spec.boxes.forEach((box, at) => {
      const [first, last] = at < columns.length ? columns[at] : [0, 0];
      const nodes = Array.from({length: last - first}, (_, row) => roomGiven(kept, spec.node(first + row), ids[first + row]));
      syncRows(box, nodes);
      nodes.forEach((node, row) => shown.set(node, ids[first + row]));
    });
    let moved = false;
    shown.forEach((id, node) => {
      const found = roomTall(kept, node, id);
      moved = moved || !kept.heights.has(id) || Math.abs(kept.heights.get(id) - found) > ROOM_FIT;
      kept.heights.set(id, found);
    });
    return {shown, moved};
  }

  /**
   * @param {Object} spec a list paged by the height it has (293): a page ends where the room left under its last entry is
   * smaller than the next entry needs (RowViews.pack()), and the boxes hold only the entries of the shown page.
   * key: the list whose page survives redraws.
   * boxes: its elements in the page, one per column of entries and all of one size, each sized by its style sheet
   * and without padding or border; the entries fill the first from top to bottom, then the next.
   * count: how many entries the list has.
   * keyOf(index): the key that names the entry for good; the place of the page hangs on it (RowViews.place()).
   * idOf(index): a text naming the entry and every state that changes its height, such as its key and whether it is
   * open; a measured height is kept under it.
   * node(index): the element of that entry.
   * gap: the pixels between two entries of a box, as the style sheet sets them.
   * show: the index of an entry the shown page must hold, -1 for none; a page the pager just turned to wins over it
   * once.
   * redraw(): draws the list anew by calling roomPage() again, once a page turns or the first box changes its size.
   * @returns {Object} {first, last, page, pages, pager, open}: [first, last) are the entries in the boxes, pager the
   * ◀ n/m ▶ of roomPager() or null while one page holds every entry, and open(index) turns to that page. An entry not
   * measured yet counts as the median of the measured ones, of which the first draw takes ROOM_SAMPLE spread over the
   * list, so n/m is exact for entries of one height and an estimate that settles while pages of different heights are
   * seen. Each entry gets --room, the height it may take, and one that needs more data-tall, so a style sheet lets that
   * one scroll inside it: the height of the box, and for an entry that grows while it is shown the room left from its
   * top on (roomLeft()), until it opens or closes, the page turns or the box takes another size. A shown entry that
   * changes its height by itself draws the list anew (watchRows()).
   */
  function roomPage(spec) {
    const kept = roomKept(spec);
    if (!spec.count || kept.height <= 0) {
      spec.boxes.forEach((box) => syncRows(box, []));
      watchRows(kept, new Map());
      Object.assign(kept, ROOM_TOP);
      return {first: 0, last: 0, page: 0, pages: 1, pager: null, open: () => null};
    }
    const [ids, keys] = [spec.idOf, spec.keyOf].map((of) => Array.from({length: spec.count}, (_, at) => of(at)));
    const must = kept.turned ? -1 : spec.show;
    const anchor = RowViews.anchorOf(kept.keys, keys);
    roomStill(kept);
    roomMeasured(kept, spec, ids, Math.max(must, anchor, 0));
    let [found, filled] = [null, {shown: new Map(), moved: true}];
    for (let tries = 0; tries < ROOM_TRIES && filled.moved; tries += 1) {
      const usual = RowViews.median([...kept.heights.values()]);
      const heights = ids.map((id) => (kept.heights.has(id) ? kept.heights.get(id) : usual));
      found = RowViews.place(kept, anchor, must, (start) => RowViews.pages(heights, kept.height, spec.gap, spec.boxes.length, start));
      filled = roomFilled(kept, spec, ids, found.pages[found.page]);
    }
    watchRows(kept, filled.shown);
    kept.rooms = roomLeft(kept);
    const {pages, page, away} = found;
    const [first, last] = RowViews.span(pages[page]);
    Object.assign(kept, {keys: keys.slice(first, last), away, first, turned: false});
    const open = (at) => {
      roomTurn(kept, keys, pages, at);
      kept.redraw();
    };
    return {first, last, page, pages: pages.length, pager: pages.length > 1 ? roomPager(spec.key, page, pages.length, open) : null, open};
  }
