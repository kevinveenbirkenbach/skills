  const DATA_WIDGET = "data";
  const DATA_RAW_TIME = "raw-time";
  const DATA_CHIPS = "item-chips";
  const DATA_POLL = 5000;
  const DATA_DEBOUNCE = 250;
  const DATA_TOP = 4;
  const DATA_END = 120;
  const DATA_LAND_TRIES = 24;
  const DATA_LAND_STEP = 250;
  const DATA_LANDED = 2400;
  const DATA_LEAST = 240;
  const DATA_KEYS = 3;
  const DATA_FOLD = 24;
  const DATA_TABLE_KEYS = {"audit/audit": ["ts", "kind", "item"], "review/records": ["section", "key", "at"], "gates/rules": ["branch", "action", "level"], "gates/parents": ["branch", "parent", "source"], "security-accepted/rows": ["date", "path", "rule"],
    "aware/commits": ["sha", "subject", "ts"], "aware/paths": ["sha", "path", "status"], "aware/tips": ["repo", "ref", "tip"], "aware/answers": ["key", "at", "value"], "flows/edges": ["source", "target", "result"], "people/people": ["id", "name", "created_ts"],
    "people/identities": ["kind", "value", "person"], "people/profile": ["key", "value", "ts"], "people/grants": ["principal", "service", "target"], "people/credentials": ["principal", "service", "state"], "people/circles": ["id", "name", "ts"], "people/circle_members": ["circle", "kind", "member"], "people/channels": ["id", "name", "ts"], "people/channel_circles": ["channel", "circle", "place"], "people/channel_transports": ["channel", "transport", "place"], "people/circle_sources": ["circle", "source", "target"], "people/mirrored_members": ["target", "member", "name"], "jobs/rows": ["created_ts", "status", "task"], "register/rows": ["key", "status", "updated"]};
  const dataView = {stores: [], open: "", tables: {}, table: "", q: "", filters: {}, drawer: "", wide: new Set(), problem: "", dom: null, page: null, seq: 0, loading: false, pending: 0, timer: 0, typing: 0, landing: "", landed: ""};

  Funnel.section(DATA_WIDGET, {kind: "show", name: "Data", items: () => [
    {id: DATA_RAW_TIME, label: "Raw time", group: "View", switch: true, fallback: false, hint: "Raw time: epoch seconds in place of the readable local time (08:00:12 or 2 min ago, the exact time in the tooltip, a click opens the Stream at that moment)"},
    {id: DATA_CHIPS, label: "Item short form", group: "View", switch: true, fallback: false, hint: "Item short form: the main fields id, job, code and status as chips in place of the cut JSON"},
  ], onChange: () => drawRows()});
  ViewStore.on(Funnel.PATH, () => drawRows());

  const dataSwitch = (id) => Funnel.flipped(DATA_WIDGET, "show").has(id);
  const tableView = (key) => ({offset: 0, q: dataView.q, filters: dataView.filters, key: key || ""});
  const dataSwitches = () => ({time: !dataSwitch(DATA_RAW_TIME), chips: dataSwitch(DATA_CHIPS)});

  /**
   * @param {string} table the open table as <store>/<table>.
   * @param {string[]} columns its columns.
   * @returns {string[]} the key columns the grid shows wide by default, in table order (302): those its DATA_TABLE_KEYS
   * entry declares, filled up from the front to DATA_KEYS when the table lacks one of them or has no entry.
   */
  function keyColumns(table, columns) {
    const keys = [...new Set([...(DATA_TABLE_KEYS[table] || []).filter((key) => columns.includes(key)), ...columns])].slice(0, DATA_KEYS);
    return columns.filter((column) => keys.includes(column));
  }

  const gridKeys = () => (dataView.page ? keyColumns(`${dataView.open}/${dataView.table}`, dataView.page.columns) : []);
  const isOpen = (keys) => (column) => keys.includes(column) || dataView.wide.has(column);

  async function fetchStores() {
    const found = await getJson("/api/data");
    if (!found.ok || !found.data) {
      dataView.problem = found.text.slice(0, 200) || "The store list did not load.";
      drawData();
      return;
    }
    dataView.stores = found.data.stores;
    dataView.problem = "";
    const first = dataView.open || (dataView.stores.find((store) => !store.created_by) || dataView.stores[0] || {}).name;
    if (first) {
      openStore(first, dataView.open === first);
    } else {
      drawData();
    }
  }

  /**
   * @param {string} name the store to open.
   * @param {boolean} keep keep the table and filters a deep link or an earlier visit picked.
   */
  async function openStore(name, keep) {
    const found = await getJson(`/api/data?db=${encodeURIComponent(name)}`);
    if (!found.ok || !found.data) {
      dataView.problem = found.text.slice(0, 200) || `${name} did not load.`;
      drawData();
      return;
    }
    const tables = found.data.tables;
    const names = Object.keys(tables);
    const table = keep && names.includes(dataView.table) ? dataView.table : names[0] || "";
    Object.assign(dataView, {open: name, tables, problem: "", table, filters: keep ? dataView.filters : {}, drawer: keep ? dataView.drawer : "", landed: keep ? dataView.landed : "", wide: keep ? dataView.wide : new Set(), pending: 0, seq: dataView.seq + 1});
    const plain = !dataView.landing && !dataView.q.trim() && !Object.values(dataView.filters).some((text) => text.trim());
    dataView.page = plain && tables[table] ? tables[table] : null;
    drawData();
    if (table && !dataView.page) {
      loadPage(true);
    }
  }

  function pickTable(name) {
    Object.assign(dataView, {table: name, filters: {}, drawer: "", landed: "", wide: new Set(), pending: 0, page: null, seq: dataView.seq + 1});
    drawData();
    loadPage(true);
  }

  /**
   * @param {boolean} reset fetch the first page again, searched and filtered on the server, and reach the deep-linked
   * row; false appends the next page of older rows.
   */
  async function loadPage(reset) {
    if (!dataView.open || !dataView.table || (!reset && (dataView.loading || !dataView.page || dataView.page.keys.length >= dataView.page.matched))) {
      return;
    }
    const seq = ++dataView.seq;
    const view = reset ? tableView(dataView.landing) : {...tableView(""), offset: dataView.page.keys.length};
    dataView.loading = true;
    const found = await getJson(DataGrid.pageRoute(dataView.open, dataView.table, view));
    dataView.loading = false;
    if (seq !== dataView.seq) {
      return;
    }
    if (!found.ok || !found.data) {
      dataView.problem = found.text.slice(0, 200) || `${dataView.table} did not load.`;
      drawData();
      return;
    }
    const page = found.data;
    dataView.problem = "";
    dataView.page = reset ? page : {...page, ...DataGrid.merged(dataView.page, page)};
    const landing = reset ? dataView.landing : "";
    if (landing) {
      dataView.landing = "";
      if (page.found !== null && page.found !== undefined) {
        Object.assign(dataView, {drawer: landing, landed: landing});
      }
    }
    drawData();
    if (landing) {
      landRow(landing, page.found !== null && page.found !== undefined);
    }
  }

  const rowOf = (key) => (dataView.dom ? dataView.dom.body.querySelector(`[data-key="${String(key).replace(/["\\]/g, "\\$&")}"]`) : null);

  function landRow(key, found) {
    const row = rowOf(key);
    if (!row || !found) {
      dataView.problem = `Row ${key} is not in ${dataView.open}/${dataView.table}.`;
      drawData();
      return;
    }
    row.scrollIntoView({block: "center"});
    row.focus({preventScroll: true});
  }

  async function followNew() {
    if (!dataView.dom || !dataView.dom.scroll.isConnected) {
      window.clearInterval(dataView.timer);
      return;
    }
    if (!dataView.page || dataView.loading || dataView.landing) {
      return;
    }
    const seq = dataView.seq;
    const found = await getJson(DataGrid.pageRoute(dataView.open, dataView.table, tableView("")));
    if (seq !== dataView.seq || !found.ok || !found.data || !dataView.page) {
      return;
    }
    const added = dataView.page.keys.length ? DataGrid.fresh(dataView.page.keys, found.data.keys) : found.data.keys.length;
    dataView.page = {...dataView.page, count: found.data.count, matched: found.data.matched};
    if (!added) {
      drawCount();
      return;
    }
    const scroll = dataView.dom.scroll;
    const atTop = scroll.scrollTop <= DATA_TOP;
    const anchor = firstVisible(scroll);
    const before = anchor ? anchor.offsetTop : 0;
    dataView.page = dataView.page.keys.length ? {...dataView.page, ...DataGrid.merged(dataView.page, found.data, added)} : found.data;
    drawRows();
    const again = anchor ? rowOf(anchor.dataset.key) : null;
    scroll.scrollTop = DataGrid.keptScroll(scroll.scrollTop, before, again ? again.offsetTop : before, atTop);
    dataView.pending = DataGrid.follow(dataView.pending, added, atTop);
    drawPill();
  }

  function firstVisible(scroll) {
    const top = scroll.scrollTop + (dataView.dom.head.offsetHeight || 0);
    return [...dataView.dom.body.querySelectorAll(".data-row")].find((row) => row.offsetTop + row.offsetHeight > top) || null;
  }

  function scrolled() {
    const scroll = dataView.dom.scroll;
    if (scroll.scrollTop <= DATA_TOP && dataView.pending) {
      dataView.pending = 0;
      drawPill();
    }
    if (scroll.scrollTop + scroll.clientHeight >= scroll.scrollHeight - DATA_END) {
      loadPage(false);
    }
  }

  function searchSoon() {
    window.clearTimeout(dataView.typing);
    dataView.typing = window.setTimeout(() => {
      Object.assign(dataView, {drawer: "", landed: "", pending: 0});
      loadPage(true);
    }, DATA_DEBOUNCE);
  }

  function storeButton(store) {
    const meta = store.created_by ? `missing: ${store.created_by} creates it` : [`${store.rows} ${store.rows === 1 ? "row" : "rows"}`, store.changed ? [" · ", when(store.changed)] : null];
    const words = store.created_by ? `${store.name}: missing, ${store.created_by} creates it` : `${store.name}: ${store.rows} ${store.rows === 1 ? "row" : "rows"}`;
    const tip = store.problem ? `${words}. Cannot read: ${store.problem}` : words;
    return h("button", {type: "button", class: "data-store", "data-store": store.name, "aria-current": String(store.name === dataView.open), "data-tip": revealed(tip), on: {click: () => openStore(store.name, false)}},
      icon("bi-database"), h("span", {class: "data-store-name"}, store.name), h("span", {class: "muted data-store-meta"}, meta), store.problem ? h("span", {class: "audit-warn", role: "note"}, `Cannot read: ${store.problem}`) : null);
  }

  function knownTargets() {
    const inbox = state.inbox || [];
    return {
      cards: new Set(inbox.map((item) => `${item.kind}:${item.id}`)),
      operator: new Set(inbox.filter((item) => item.kind === "operator").map((item) => item.id)),
      queue: new Set((state.queue_jobs || []).map((job) => job.id)),
    };
  }

  function landOn(selector, tries) {
    const node = document.querySelector(`#main ${selector}`);
    if (!node) {
      if (tries > 0) {
        window.setTimeout(() => landOn(selector, tries - 1), DATA_LAND_STEP);
      }
      return;
    }
    if (node.tagName === "DETAILS") {
      node.open = true;
    }
    node.scrollIntoView({block: "center"});
    node.classList.add("data-landed");
    window.setTimeout(() => node.classList.toggle("data-landed", node.dataset.key === dataView.landed), DATA_LANDED);
  }

  function targetNode(found, known) {
    const place = DataLinks.resolve(found, known);
    if (!place.live) {
      return h("span", {class: "data-link data-gone", "data-target": found.kind, "data-tip": `${found.label}: gone`}, revealed(found.label));
    }
    return h("a", {class: "data-link", href: place.hash, "data-target": found.kind, "data-tip": `Open ${found.label}`, on: {click: (event) => {
      event.stopPropagation();
      if (found.kind === "card" || found.kind === "decision" || found.kind === "file") {
        toFront(found.key);
      }
      window.setTimeout(() => landOn(place.land, DATA_LAND_TRIES), 0);
    }}}, icon("bi-box-arrow-up-right"), revealed(found.label));
  }

  function actorNode(value) {
    const key = DataLinks.actorAgent(value, (who) => (people()[agentKey(who)] ? agentKey(who) : null));
    if (!key) {
      return revealed(DataGrid.shown(value));
    }
    return h("a", {class: "data-link agent-link", href: "#agents", "data-target": "agent", "data-tip": `Open ${value} in Agents`, on: {click: (event) => {
      event.stopPropagation();
      window.setTimeout(() => openAgent(key), 0);
    }}}, ringedFace(key, false, {named: false, px: AvatarBadge.CHIP}), h("span", {class: "agent-name"}, revealed(value)));
  }

  function timeNode(ts) {
    return h("button", {type: "button", class: "linkish data-time", "data-ts": ts, "data-tip": `${stampOf(ts).toLocaleString("en-GB")}: open the Stream at that moment`, on: {click: (event) => {
      event.stopPropagation();
      setWindow(ts - 3600, ts + 60);
      go("stream", null);
    }}}, icon("bi-clock"), DataGrid.clock(ts, nowSeconds()));
  }

  function cellNode(column, value, record, known, switches) {
    if (column === "actor") {
      return actorNode(value);
    }
    if (switches.time && DataGrid.isTime(column, value)) {
      return timeNode(value);
    }
    const targets = DataLinks.targetsOf(column, value, record);
    const chips = switches.chips ? DataGrid.chips(value) : null;
    const body = chips ? h("span", {class: "data-chips"}, chips.map(([name, text]) => h("span", {class: "chip data-chip", "data-field": name}, revealed(text))))
      : revealed(DataGrid.shown(value));
    const whole = !chips && targets.some((found) => found.label === DataGrid.shown(value).trim());
    return targets.length ? [targets.map((found) => targetNode(found, known)), whole ? null : body] : body;
  }

  /**
   * @param {string} key the row to show in the drawer; the open row or "" closes it.
   */
  function openRow(key) {
    Object.assign(dataView, {drawer: key === dataView.drawer ? "" : key, landed: ""});
    drawRows();
    const again = rowOf(key);
    if (again) {
      again.focus();
    }
  }

  const dataDrawerOpen = () => Boolean(dataView.dom && dataView.dom.drawer.isConnected && !dataView.dom.drawer.hidden);
  const closeDataDrawer = () => openRow(dataView.drawer);

  function dataRow(columns, key, row, at, known, switches, open) {
    const record = DataGrid.rowObject(columns, row);
    return h("tr", {class: dataView.landed === key ? "data-row data-landed" : "data-row", tabindex: 0, "data-row": String(at), "data-key": key, "aria-expanded": String(dataView.drawer === key), on: {click: () => openRow(key), keydown: (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openRow(key);
      }
    }}}, row.map((value, index) => (open(columns[index]) ? h("td", {class: "data-cell", "data-tip": DataGrid.shown(value) || null}, cellNode(columns[index], value, record, known, switches))
      : h("td", {class: "data-cell data-folded"}))));
  }

  function fieldNode(column, value, record, known, switches) {
    if (value === null || value === undefined) {
      return h("span", {class: "muted"}, "–");
    }
    const parsed = record[column];
    if (parsed && typeof parsed === "object" && !(switches.chips && DataGrid.chips(value))) {
      return [DataLinks.targetsOf(column, value, record).map((found) => targetNode(found, known)), h("pre", {class: "data-field-json"}, revealed(JSON.stringify(parsed, null, 2)))];
    }
    return cellNode(column, value, record, known, switches);
  }

  function drawDrawer() {
    const drawer = dataView.dom.drawer;
    const page = dataView.page;
    const at = page && dataView.drawer ? page.keys.indexOf(dataView.drawer) : -1;
    drawer.hidden = at < 0;
    if (at < 0) {
      drawer.dataset.row = "";
      drawer.replaceChildren();
      return;
    }
    const [key, columns, row] = [dataView.drawer, page.columns, page.rows[at]];
    const switches = dataSwitches();
    const sig = JSON.stringify([key, columns, row, switches]);
    if (drawer.dataset.row === sig) {
      return;
    }
    drawer.dataset.row = sig;
    const record = DataGrid.rowObject(columns, row);
    const known = knownTargets();
    drawer.setAttribute("aria-label", `Row ${key}`);
    drawer.replaceChildren(
      h("header", {class: "data-drawer-head"}, h("strong", {}, revealed(`Row ${key}`)), h("button", {type: "button", class: "btn small ghost", "aria-label": "Close the row", on: {click: () => openRow(key)}}, icon("bi-x-lg"))),
      h("dl", {class: "data-fields"}, columns.map((column, index) => [h("dt", {}, revealed(column)), h("dd", {"data-drawer-field": column}, fieldNode(column, row[index], record, known, switches))])),
      h("details", {class: "data-raw"}, h("summary", {}, "JSON"), h("pre", {class: "audit-payload", "aria-label": `Row ${key} as JSON`}, revealedLines(DataGrid.rowJson(columns, row)))));
  }

  function drawCount() {
    const page = dataView.page;
    if (!dataView.dom) {
      return;
    }
    const filtered = page && page.matched !== page.count ? ` (${page.matched} match)` : "";
    dataView.dom.count.textContent = page ? `${page.keys.length} of ${page.count} rows${filtered}` : "";
  }

  function drawPill() {
    if (!dataView.dom) {
      return;
    }
    const text = DataGrid.pill(dataView.pending);
    dataView.dom.pill.hidden = !text;
    dataView.dom.pill.textContent = text;
  }

  function drawRows() {
    if (!dataView.dom) {
      return;
    }
    const page = dataView.page;
    const columns = page ? page.columns : [];
    const rows = page ? page.rows : [];
    const known = knownTargets();
    const open = isOpen(gridKeys());
    drawHead();
    drawCount();
    const filtered = dataView.q.trim() || Object.values(dataView.filters).some((text) => text.trim());
    keepFocus(dataView.dom.body, () => dataView.dom.body.replaceChildren(...(rows.length ? rows.map((row, at) => dataRow(columns, page.keys[at], row, at, known, dataSwitches(), open))
      : [h("tr", {}, h("td", {class: "muted", colspan: Math.max(columns.length, 1)}, page ? (filtered ? "No rows match." : "No rows.") : "…"))])));
    drawDrawer();
    drawPill();
  }

  function foldColumn(column) {
    if (!dataView.wide.delete(column)) {
      dataView.wide.add(column);
    }
    drawRows();
  }

  function headCell(column, keys) {
    if (keys.includes(column)) {
      return h("th", {scope: "col", "data-column": column}, revealed(column));
    }
    const wide = dataView.wide.has(column);
    return h("th", {scope: "col", "data-column": column, class: wide ? "data-wide" : "data-fold"}, h("button", {type: "button", class: "data-col", "aria-expanded": String(wide),
      "data-tip": wide ? `${column}: fold the column` : `${column}: show the column`, on: {click: () => foldColumn(column)}}, icon(wide ? "bi-arrows-angle-contract" : "bi-arrows-angle-expand"), revealed(column)));
  }

  function colOf(column, open) {
    const col = h("col", {"data-column": column});
    col.style.width = open(column) ? "" : `${DATA_FOLD}px`;
    return col;
  }

  function filterCount() {
    const active = Object.values(dataView.filters).filter((text) => text.trim()).length;
    return active ? `Column filters (${active})` : "Column filters";
  }

  function drawDataFilters(columns) {
    const menu = dataView.dom.filters;
    const sig = JSON.stringify([dataView.open, dataView.table, columns]);
    menu.hidden = !columns.length;
    if (menu.dataset.columns === sig) {
      return;
    }
    menu.dataset.columns = sig;
    const counted = h("span", {}, filterCount());
    const summary = h("summary", {class: "btn small ghost", "aria-label": filterCount(), "data-tip": "Column filters: one search field per column"}, icon("bi-funnel"), counted);
    const input = (column) => h("label", {class: "data-filter-row"}, h("span", {class: "muted"}, revealed(column)), h("input", {class: "field data-filter", type: "search", placeholder: "Filter",
      "data-no-history": "a narrowing filter of one column", "aria-label": `Filter ${column}`, value: dataView.filters[column] || null, on: {input: (event) => {
        dataView.filters = {...dataView.filters, [column]: event.target.value};
        counted.textContent = filterCount();
        summary.setAttribute("aria-label", filterCount());
        searchSoon();
      }}}));
    menu.replaceChildren(summary, h("div", {class: "data-filter-list"}, columns.map(input)));
  }

  function drawHead() {
    const columns = dataView.page ? dataView.page.columns : [];
    const keys = gridKeys();
    drawDataFilters(columns);
    const sig = JSON.stringify([dataView.open, dataView.table, columns, keys, [...dataView.wide].sort()]);
    if (dataView.dom.head.dataset.columns === sig) {
      return;
    }
    dataView.dom.head.dataset.columns = sig;
    dataView.dom.cols.replaceChildren(...columns.map((column) => colOf(column, isOpen(keys))));
    dataView.dom.head.replaceChildren(h("tr", {}, columns.map((column) => headCell(column, keys))));
  }

  function storeNote() {
    const store = dataView.stores.find((each) => each.name === dataView.open);
    if (!store) {
      return dataView.stores.length ? "" : "Loading …";
    }
    if (store.created_by) {
      return `${store.name} does not exist yet: ${store.created_by} creates it.`;
    }
    return Object.keys(dataView.tables).length ? "" : `${store.name} holds no rows.`;
  }

  function drawData() {
    if (!dataView.dom) {
      return;
    }
    dataView.dom.warn.hidden = !dataView.problem;
    dataView.dom.warn.textContent = dataView.problem;
    const stores = pagedRows("data-stores", dataView.stores, drawData);
    dataView.dom.stores.replaceChildren(...stores.shown.map(storeButton), ...(stores.pager ? [stores.pager] : []));
    const names = Object.keys(dataView.tables);
    dataView.dom.tables.hidden = names.length < 2;
    dataView.dom.tables.replaceChildren(...names.map((name) => h("button", {type: "button", role: "tab", "data-table": name, "aria-selected": String(name === dataView.table), "aria-label": revealed(name), "data-tip": revealed(`${name}: ${dataView.tables[name].count} rows`), on: {click: () => pickTable(name)}},
      revealed(name), h("span", {class: "muted"}, ` ${dataView.tables[name].count}`))));
    const note = storeNote();
    dataView.dom.note.hidden = !note;
    dataView.dom.note.textContent = note;
    drawRows();
    fitBox();
  }

  function fitBox() {
    const box = dataView.dom && dataView.dom.box;
    const head = document.getElementById("head");
    const dock = document.getElementById("dock");
    if (!box || !box.isConnected || !head || !dock) {
      return;
    }
    const height = DataGrid.boxHeight(head.getBoundingClientRect().bottom, dock.getBoundingClientRect().top, box.getBoundingClientRect().top, DATA_LEAST);
    box.style.height = `${height}px`;
  }

  /**
   * @returns {HTMLElement} the Data tab (242, 268, 302): one box between the top and the bottom bar, left every hub store
   * with its rows and last change, right the open store's table under a sticky head, its key columns wide and every other
   * one a vertical label a click widens; a row click opens a side drawer with all fields that Esc or its close button
   * shuts. Search, column filters and view switches sit in the bottom bar; new rows follow live, the end loads older
   * ones, #data/<store>/<table>/<key> opens a row in the drawer, ids link to their views. Read-only.
   */
  function dataScreen() {
    window.clearInterval(dataView.timer);
    const linked = DataGrid.deepLink(window.location.hash);
    if (linked) {
      Object.assign(dataView, {open: linked.store, table: linked.table, landing: linked.key, landed: "", q: "", filters: {}, drawer: "", wide: new Set(), page: null});
    }
    const search = h("input", {class: "field", type: "search", placeholder: "Search every column", "data-no-history": "a narrowing search of one table", "aria-label": "Search the rows", value: dataView.q || null, on: {input: () => {
      dataView.q = search.value;
      searchSoon();
    }}});
    const pill = h("button", {type: "button", class: "btn small primary data-pill", hidden: true, "data-tip": "Jump to the newest rows", on: {click: () => {
      dataView.dom.scroll.scrollTo({top: 0, behavior: "smooth"});
      dataView.pending = 0;
      drawPill();
    }}});
    const scroll = h("div", {class: "data-scroll", on: {scroll: () => scrolled()}});
    dataView.dom = {
      stores: h("nav", {class: "data-stores", "aria-label": "Stores"}), tables: h("div", {class: "segmented data-tables", role: "tablist", "aria-label": "Tables", hidden: true}),
      cols: h("colgroup", {}), head: h("thead", {}), body: h("tbody", {}), count: h("span", {class: "muted data-count", "aria-live": "polite"}),
      filters: h("details", {class: "data-filter-menu", hidden: true}), drawer: h("aside", {class: "data-drawer", hidden: true}),
      warn: h("p", {class: "audit-warn", role: "alert", hidden: true}), note: h("p", {class: "muted data-note", hidden: true}), pill, scroll, box: null,
    };
    scroll.append(h("table", {class: "table data-grid"}, dataView.dom.cols, dataView.dom.head, dataView.dom.body));
    dataView.dom.box = h("section", {class: "data-screen", "aria-label": "Data"},
      PageBar.tools("data", boxHead("Data", "filters data-head", search, dataView.dom.filters, dataView.dom.count, Funnel.button(() => [DATA_WIDGET], "Data view settings", DATA_WIDGET))), dataView.dom.stores,
      h("div", {class: "data-main"}, dataView.dom.warn, dataView.dom.tables, dataView.dom.note, pill, scroll, dataView.dom.drawer));
    window.setTimeout(() => {
      fetchStores();
      fitBox();
    }, 0);
    dataView.timer = window.setInterval(followNew, DATA_POLL);
    return dataView.dom.box;
  }

  window.addEventListener("resize", () => fitBox());
