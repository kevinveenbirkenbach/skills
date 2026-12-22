  const REPAGE_MS = 150;
  const DRAG_TURN_MS = 800;
  const FIT_TRIES = 40;
  const FIT_EXEMPT = "pre, code, .code-box, [class*='diff'], .data-scroll";
  const leafPages = {};
  const leafPaging = {timer: 0, frame: 0, fitting: false, redraws: new Map(), shown: new Map(), stuck: new Map(), full: new Map(), first: new Set(), dragTurn: {key: "", at: 0}};

  /**
   * @param {string} key the list whose page survives redraws.
   * @param {Array} rows the list's entries in order.
   * @param {Function} redraw draws the list anew in place and at once: once a page turns, once a resize changes the
   * window height, and once fitLeaf() shrinks the page.
   * @param {Object} [paging] {label, first, fixed, weight, spare, drag}, each optional: label(entries of one page) names that
   * page's dot, so the pager shows one dot per page beside n/m and a dot opens its page; first lets fitLeaf() shrink
   * this list before every other one and growLeaf() grow it after every other one, as the board's lanes before their
   * cells (decision 6a49bc23); fixed pins the page size, which fitLeaf() then leaves alone, as one section group per
   * page (decision 26110afb); weight(entry) counts an entry as that many rows, so a page holds consecutive entries up
   * to the page size in rows and at least one, as board lanes of different heights (decision 6a49bc23); spare(entry)
   * names an entry that leaves the pages while the list takes more than one page, as an empty lane; drag() names a
   * drag under way that a hover over ◀ or ▶ turns the page for, as a board card on its way to another lane (decision
   * 76a6d0c7).
   * @returns {Object} {shown, pager, page, pageOf, open}: the entries of the shown page and the ◀ n/m ▶ pager that turns
   * the pages in place of a scroll bar; pager is null and page, pageOf and open are absent while one page holds them
   * all; page is the shown page's index, pageOf(entry) the index of the page holding it, -1 for none, and open(index)
   * turns to that page. A page holds Nav.pageSize() of the window height
   * until fitLeaf() measured that fewer fit the leaf; a changed page size keeps the first row the list showed. A
   * caller whose list may fit one page under a smaller size marks its box with data-paged="<key>", so fitLeaf() keeps
   * the list while it shows no pager.
   */
  function pagedRows(key, rows, redraw, paging = {}) {
    const height = window.innerHeight;
    const kept = leafPages[key];
    const size = paging.fixed || (kept && kept.height === height ? kept.size : Nav.pageSize(height));
    const split = (list) => (paging.weight ? weightedPages(list, size, paging.weight) : Array.from({length: Math.max(1, Math.ceil(list.length / size))}, (_, at) => [at * size, Math.min(list.length, (at + 1) * size)]));
    const whole = split(rows);
    const thin = paging.spare && whole.length > 1 ? rows.filter((row) => !paging.spare(row)) : rows;
    const list = thin.length ? thin : rows;
    const bounds = list === rows ? whole : split(list);
    const pages = bounds.length;
    const anchor = kept && kept.grew ? kept.last : kept ? kept.first : 0;
    const asked = !kept ? 0 : kept.page !== null && kept.size === size ? kept.page : bounds.findIndex(([, end]) => anchor < end);
    const page = Math.min(Math.max(0, asked < 0 ? pages - 1 : asked), pages - 1);
    const [first, last] = bounds[page];
    leafPages[key] = {page, size, height, first, last: Math.max(first, last - 1), tail: page === pages - 1};
    if (paging.fixed) {
      leafPaging.redraws.delete(key);
      leafPaging.shown.delete(key);
    } else {
      leafPaging.redraws.set(key, redraw);
      leafPaging.shown.set(key, paging.weight ? list.slice(first, last).reduce((sum, row) => sum + paging.weight(row), 0) : last - first);
    }
    leafPaging.first[paging.first ? "add" : "delete"](key);
    fitSoon();
    if (pages < 2) {
      return {shown: list, pager: null};
    }
    const open = (at) => {
      leafPages[key] = {page: at, size, height, first: bounds[at][0], last: Math.max(bounds[at][0], bounds[at][1] - 1), tail: at === pages - 1};
      redraw();
    };
    const turn = (step, label, glyph, off) => h("button", {type: "button", class: "btn small ghost leaf-pager-turn", "aria-label": label, "data-tip": label, disabled: off,
      on: {click: () => open(page + step), ...(paging.drag && !off ? {dragenter: dragTurn(key, () => open(page + step), paging.drag)} : {})}}, glyph);
    const dot = (at) => {
      const label = paging.label(list.slice(...bounds[at]));
      return h("button", {type: "button", class: "leaf-pager-dot", "aria-label": label, "data-tip": label, "aria-current": at === page ? "page" : null, on: {click: () => open(at)}});
    };
    const dots = paging.label ? h("span", {class: "leaf-pager-dots", role: "group", "aria-label": "Page"}, Array.from({length: pages}, (_, at) => dot(at))) : null;
    const pager = h("div", {class: "leaf-pager", role: "group", "aria-label": "Pages", "data-pager": key},
      turn(-1, "Previous page", "◀", page === 0), dots, h("span", {class: "leaf-pager-at", "aria-live": "polite"}, `${page + 1}/${pages}`), turn(1, "Next page", "▶", page === pages - 1));
    const pageOf = (row) => {
      const at = list.indexOf(row);
      return at < 0 ? -1 : bounds.findIndex(([start, end]) => at >= start && at < end);
    };
    return {shown: list.slice(first, last), pager, page, pageOf, open};
  }

  /**
   * @param {string} key the paged list.
   * @param {Function} turn opens the page one step away.
   * @param {Function} dragging () => whether a drag the list takes is under way.
   * @returns {Function} the dragenter handler of a ◀ or ▶ turn (decision 76a6d0c7): entering it while dragging turns one
   * page; the turn redrawn under the pointer, entered again within DRAG_TURN_MS, turns no further, so one hover turns
   * one page and the drag goes on to a cell of the new page.
   */
  function dragTurn(key, turn, dragging) {
    return () => {
      const now = Date.now();
      const last = leafPaging.dragTurn;
      if (dragging() && !(last.key === key && now - last.at < DRAG_TURN_MS)) {
        leafPaging.dragTurn = {key, at: now};
        turn();
      }
    };
  }

  /**
   * @param {string} key a paged list.
   * @param {number} at the index of a row its next pagedRows() call shows, -1 for none: opens the page that holds it
   * once the kept page does not.
   */
  function showRow(key, at) {
    const kept = leafPages[key];
    if (kept && at >= 0 && (at < kept.first || at >= kept.first + kept.size)) {
      leafPages[key] = {...kept, page: null, first: at, grew: false};
    }
  }

  /**
   * @param {Array} rows the list's entries in order.
   * @param {number} size how many rows one page holds.
   * @param {Function} weight (entry) => how many rows the entry counts as.
   * @returns {number[][]} [start, end) of each page: consecutive entries while their weights fit size, at least one.
   */
  function weightedPages(rows, size, weight) {
    const bounds = [];
    let start = 0;
    while (start < rows.length) {
      let [end, sum] = [start + 1, weight(rows[start])];
      while (end < rows.length && sum + weight(rows[end]) <= size) {
        sum += weight(rows[end]);
        end += 1;
      }
      bounds.push([start, end]);
      start = end;
    }
    return bounds.length ? bounds : [[0, 0]];
  }

  /**
   * @param {string} key the leaf whose blocks page, such as the sections of a form.
   * @param {Element} box the element that holds the blocks.
   * @param {Element[]} blocks its blocks in order; a block off the shown page leaves box and keeps what was typed in it.
   * @param {Element[]} tail what stays after the pager on every page, such as a save button.
   * @param {Object} [keep] pagedRows()'s paging of the blocks, such as {first: true} so the blocks page before every
   * list inside them, or {fixed: 1, label} for one named section per page; given, a block off the shown page stays in
   * box as hidden instead, so a form still holds, checks and submits its fields.
   * @returns {Element} box with the blocks of the shown page, the ◀ n/m ▶ pager while they take more than one page, and
   * tail.
   */
  function pagedBlocks(key, box, blocks, tail, keep) {
    const draw = () => {
      const {shown, pager} = pagedRows(key, blocks, draw, keep || {});
      if (keep) {
        box.dataset.blocks = key;
        blocks.forEach((block) => {
          block.hidden = !shown.includes(block);
        });
      }
      box.replaceChildren(...(keep ? blocks : shown), ...(pager ? [pager] : []), ...tail);
    };
    draw();
    return box;
  }

  function repageLeaf() {
    window.clearTimeout(leafPaging.timer);
    leafPaging.timer = window.setTimeout(() => {
      const height = window.innerHeight;
      new Set([...leafPaging.redraws].filter(([key]) => leafPages[key].height !== height).map(([, redraw]) => redraw)).forEach((redraw) => redraw());
    }, REPAGE_MS);
  }

  function fitSoon() {
    if (!leafPaging.frame && !leafPaging.fitting) {
      leafPaging.frame = window.requestAnimationFrame(fitLeaf);
    }
  }

  /**
   * @returns {number} how many pixels the leaf frame #main and every scroll box in it hold beyond their heights,
   * summed, so a list that shrinks one box counts even while another box overflows more; a code or diff box and a
   * data table, whose end loads older rows (302), scroll by design (FIT_EXEMPT) and count not.
   */
  function leafOverflow() {
    const main = document.getElementById("main");
    const over = (node) => node.scrollHeight - node.clientHeight;
    const boxes = [...main.querySelectorAll("*")].filter((node) => over(node) > 1 && /auto|scroll/.test(getComputedStyle(node).overflowY) && !node.closest(FIT_EXEMPT));
    return Math.max(over(main), 0) + boxes.reduce((sum, node) => sum + over(node), 0);
  }

  /**
   * @param {string} key a list of leafPaging.shown.
   * @returns {string} the window height and shown row count under which a smaller page of the list freed no pixel.
   */
  const fitStuck = (key) => `${window.innerHeight}:${leafPaging.shown.get(key)}`;

  /**
   * @param {string} key a paged list.
   * @returns {Element|null} its pager in the leaf, else its data-paged box there, null once the list left the leaf.
   */
  const fitListed = (key) => document.querySelector(`#main [data-pager="${CSS.escape(key)}"], #main [data-paged="${CSS.escape(key)}"]`);

  /**
   * @param {Object} kept the list's leafPages entry.
   * @param {number} size its new page size.
   * @returns {Object} the entry under the new size: pagedRows() opens the page that holds the first row kept showed, or
   * under a larger size the page that holds its last row, so a shrink and the grow back land on the page they left.
   */
  const resized = (kept, size) => ({page: null, first: kept.first, last: kept.last === undefined ? kept.first : kept.last, grew: size > kept.size, size, height: window.innerHeight});

  /**
   * @param {number} over leafOverflow() after the shrinking.
   * Gives a paged list one row more per try while that adds no overflow, up to its window-height page size, so a page
   * cut during a passing overflow grows back; the size where one row more overflowed is remembered per window height,
   * shown count and leaf overflow in leafPaging.full, so a freed room tries again. The last page grows not: a larger
   * size adds no row there and only moves its start past rows it shows, which the shrink of the page before takes back,
   * so a row between them would show on no page.
   */
  function growLeaf(over) {
    const most = Nav.pageSize(window.innerHeight);
    const full = (key) => `${fitStuck(key)}:${Math.round(over)}`;
    const open = (key) => leafPages[key] && leafPages[key].size < most && !leafPages[key].tail && leafPaging.full.get(key) !== full(key) && fitListed(key);
    const lastOf = (key) => Number(leafPaging.first.has(key));
    for (let tries = 0; tries < FIT_TRIES; tries += 1) {
      const key = [...leafPaging.shown.keys()].sort((one, two) => lastOf(one) - lastOf(two)).find(open);
      if (!key) {
        return;
      }
      const [kept, redraw] = [leafPages[key], leafPaging.redraws.get(key)];
      if (!redraw) {
        leafPaging.full.set(key, full(key));
        continue;
      }
      leafPages[key] = resized(kept, kept.size + 1);
      redraw();
      if (leafOverflow() > over + 0.5) {
        leafPages[key] = kept;
        redraw();
        leafPaging.full.set(key, full(key));
      }
    }
  }

  function fitLeaf() {
    leafPaging.frame = 0;
    if (viewShift.updating) {
      fitSoon();
      return;
    }
    leafPaging.fitting = true;
    const shifting = viewShift.running;
    viewShift.running = true;
    const helped = new Set();
    try {
      let [over, step] = [leafOverflow(), 1];
      const before = new Map();
      for (let tries = 0; over > 0 && tries < FIT_TRIES; tries += 1) {
        const firstOf = ([key]) => Number(leafPaging.first.has(key));
        const ranked = [...leafPaging.shown].filter(([key, rows]) => rows > 1 && leafPaging.stuck.get(key) !== fitStuck(key)).sort((one, two) => firstOf(two) - firstOf(one) || two[1] - one[1]);
        if (!ranked.length) {
          break;
        }
        const [[key, count], second] = [ranked[0], ranked.length > 1 ? ranked[1][1] : 1];
        const kept = leafPages[key];
        if (!before.has(key)) {
          before.set(key, kept);
        }
        const size = count > second ? Math.max(second, count - step) : count - 1;
        leafPages[key] = resized(kept, size);
        const redraw = leafPaging.redraws.get(key);
        if (redraw) {
          redraw();
        }
        if (!redraw || !fitListed(key)) {
          leafPages[key] = kept;
          leafPaging.shown.delete(key);
          leafPaging.redraws.delete(key);
          leafPaging.first.delete(key);
          tries -= 1;
          continue;
        }
        const next = leafOverflow();
        if (Math.abs(next - over) < 1) {
          leafPages[key] = helped.has(key) ? kept : before.get(key);
          redraw();
          leafPaging.stuck.set(key, fitStuck(key));
          step = 1;
          continue;
        }
        if (next < over) {
          helped.add(key);
        }
        const freed = (over - next) / (count - size);
        step = freed > 0 ? Math.max(1, Math.ceil(next / freed)) : 1;
        over = next;
      }
      growLeaf(over);
    } finally {
      viewShift.running = shifting;
      leafPaging.fitting = false;
    }
    if (helped.size) {
      window.setTimeout(fitSoon, REPAGE_MS);
    }
  }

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
   * opens or a field in it grows, so the page ends where the height ends again and nothing of the entry is cut off;
   * the page that then holds that entry shows.
   */
  function watchRows(kept, shown) {
    if (!kept.sizes) {
      kept.sizes = new ResizeObserver(() => {
        window.cancelAnimationFrame(kept.sized);
        kept.sized = window.requestAnimationFrame(() => {
          const grown = [...kept.shown].find(([node, id]) => node.isConnected && Math.abs(node.getBoundingClientRect().height - kept.heights.get(id)) > ROOM_FIT);
          if (grown) {
            [, kept.grown] = grown;
            kept.redraw();
          }
        });
      });
    }
    [...kept.shown.keys()].filter((node) => !shown.has(node)).forEach((node) => kept.sizes.unobserve(node));
    [...shown.keys()].filter((node) => !kept.shown.has(node)).forEach((node) => kept.sizes.observe(node));
    kept.shown = shown;
  }

  /**
   * @param {string} key a list of roomPage().
   * Turns it back to its first page for its next draw.
   */
  function roomRewind(key) {
    if (leafRooms[key]) {
      leafRooms[key].first = 0;
    }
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
   * A list paged by the height it has (293): a page ends where the room left under its last entry is smaller than
   * the next entry needs (RowViews.pack()), and the boxes hold only the entries of the shown page.
   * @param {Object} spec
   * key: the list whose page survives redraws.
   * boxes: its elements in the page, one per column of entries and all of one size, each sized by its style sheet
   * and without padding or border; the entries fill the first from top to bottom, then the next.
   * count: how many entries the list has.
   * idOf(index): a text naming the entry and every state that changes its height, such as its key and whether it is
   * open; a measured height is kept under it.
   * node(index): the element of that entry.
   * gap: the pixels between two entries of a box, as the style sheet sets them.
   * show: the index of an entry the shown page must hold, -1 to stay on the page that holds the first entry shown
   * before; a page the pager just turned to wins over it once.
   * redraw(): draws the list anew by calling roomPage() again, once a page turns or the first box changes its size.
   * @returns {Object} {first, last, page, pages, pager, open}: [first, last) are the entries in the boxes, pager the
   * ◀ n/m ▶ of roomPager() or null while one page holds every entry, and open(index) turns to that page. An entry not
   * measured yet counts as the median of the measured ones, of which the first draw takes ROOM_SAMPLE spread over the
   * list, so n/m is exact for entries of one height and an estimate that settles while pages of different heights are
   * seen. Each box gets --room, its height, and an entry taller than it data-tall, so a style sheet lets that one
   * scroll inside the page it fills. A shown entry that changes its height by itself draws the list anew
   * (watchRows()).
   */
  function roomPage(spec) {
    const kept = leafRooms[spec.key] || (leafRooms[spec.key] = {first: 0, turned: false, heights: new Map(), width: 0, height: 0, box: null, watch: null, frame: 0, sizes: null, sized: 0, shown: new Map(), grown: null, redraw: spec.redraw});
    kept.redraw = spec.redraw;
    const [lead] = spec.boxes;
    const across = spec.boxes.length;
    watchRoom(kept, lead);
    const {width, height} = lead.getBoundingClientRect();
    if (Math.abs(width - kept.width) > ROOM_FIT) {
      kept.heights.clear();
    }
    Object.assign(kept, {width, height});
    if (!spec.count || height <= 0) {
      spec.boxes.forEach((box) => syncRows(box, []));
      watchRows(kept, new Map());
      kept.first = 0;
      return {first: 0, last: 0, page: 0, pages: 1, pager: null, open: () => null};
    }
    const ids = Array.from({length: spec.count}, (_, at) => spec.idOf(at));
    if (kept.heights.size > 2 * spec.count + 64) {
      const live = new Set(ids);
      [...kept.heights.keys()].filter((id) => !live.has(id)).forEach((id) => kept.heights.delete(id));
    }
    const grown = kept.grown === null ? -1 : ids.indexOf(kept.grown);
    const anchor = Math.min(grown >= 0 ? grown : spec.show >= 0 && !kept.turned ? spec.show : kept.first, spec.count - 1);
    [kept.turned, kept.grown] = [false, null];
    spec.boxes.forEach((box) => box.style.setProperty("--room", `${height}px`));
    const tall = (node) => {
      node.toggleAttribute("data-tall", node.scrollHeight > height + 1);
      return node.getBoundingClientRect().height;
    };
    if (!kept.heights.size) {
      const stride = Math.max(1, Math.floor(spec.count / ROOM_SAMPLE));
      const picks = [...new Set([anchor, ...Array.from({length: Math.min(ROOM_SAMPLE, spec.count)}, (_, at) => at * stride)])];
      const sample = picks.map((at) => spec.node(at));
      syncRows(lead, sample);
      sample.forEach((node, at) => kept.heights.set(ids[picks[at]], tall(node)));
    }
    let [chunks, page, shown] = [[[0, 0]], 0, new Map()];
    for (let tries = 0; tries < ROOM_TRIES; tries += 1) {
      const usual = RowViews.median([...kept.heights.values()]);
      chunks = RowViews.pack(ids.map((id) => (kept.heights.has(id) ? kept.heights.get(id) : usual)), height, spec.gap);
      page = Math.floor(RowViews.pageOf(chunks, anchor) / across);
      const filled = spec.boxes.map((box, at) => {
        const [first, last] = chunks[page * across + at] || [0, 0];
        const nodes = Array.from({length: last - first}, (_, row) => spec.node(first + row));
        syncRows(box, nodes);
        return [first, nodes];
      });
      shown = new Map(filled.flatMap(([first, nodes]) => nodes.map((node, at) => [node, ids[first + at]])));
      const moved = filled.flatMap(([first, nodes]) => nodes.filter((node, at) => {
        const found = tall(node);
        const same = kept.heights.has(ids[first + at]) && Math.abs(kept.heights.get(ids[first + at]) - found) <= ROOM_FIT;
        kept.heights.set(ids[first + at], found);
        return !same;
      }));
      if (!moved.length) {
        break;
      }
    }
    watchRows(kept, shown);
    const pages = Math.ceil(chunks.length / across);
    const [first, last] = [chunks[page * across][0], chunks[Math.min(chunks.length, (page + 1) * across) - 1][1]];
    kept.first = first;
    const open = (at) => {
      kept.first = chunks[Math.min(Math.max(at, 0), pages - 1) * across][0];
      kept.turned = true;
      kept.redraw();
    };
    return {first, last, page, pages, pager: pages > 1 ? roomPager(spec.key, page, pages, open) : null, open};
  }
