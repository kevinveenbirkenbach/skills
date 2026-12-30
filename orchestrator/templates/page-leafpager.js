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

  /**
   * @param {string} key the leaf.
   * @param {Element[]} sections its sections in order, each with an aria-label.
   * @returns {Element} a box that shows one section per page, each named by a dot.
   */
  const sectionPages = (key, sections) => pagedBlocks(key, h("div", {class: "stack"}), sections, [], {fixed: 1, label: ([section]) => section.getAttribute("aria-label")});

  /**
   * @param {string} key the list.
   * @param {Element} box the list's own element, such as a ul or a tbody: gets the rows of the shown page.
   * @param {Element[]} rows its rows in order; one off the shown page keeps what was typed in it.
   * @returns {Element} what stands below the list: its ◀ n/m ▶ pager while it takes more than one page.
   */
  function pagedInto(key, box, rows) {
    const pages = h("div", {"data-paged": key});
    const draw = () => {
      const {shown, pager} = pagedRows(key, rows, draw);
      box.replaceChildren(...shown);
      pages.replaceChildren(...(pager ? [pager] : []));
    };
    draw();
    return pages;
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
   * @param {string} key a paged list.
   * @returns {boolean} whether it stands in a section off the shown page: no room it gives up counts there, so
   * fitLeaf() and growLeaf() leave it until its section is shown.
   */
  const fitAside = (key) => {
    const node = fitListed(key);
    return Boolean(node && node.closest("[hidden]"));
  };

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
    const open = (key) => leafPages[key] && leafPages[key].size < most && !leafPages[key].tail && leafPaging.full.get(key) !== full(key) && fitListed(key) && !fitAside(key);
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
        const ranked = [...leafPaging.shown].filter(([key, rows]) => rows > 1 && leafPaging.stuck.get(key) !== fitStuck(key) && !fitAside(key)).sort((one, two) => firstOf(two) - firstOf(one) || two[1] - one[1]);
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
