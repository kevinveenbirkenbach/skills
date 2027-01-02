const Nav = (() => {
  "use strict";
  const TABS = [["home", "Home"], ["stream", "Stream"], ["rules", "Controls"], ["radio", "Radio"], ["agents", "Agents"], ["artifacts", "Artifacts"], ["tasks", "Tasks"], ["harbour", "Harbour"], ["resources", "Resources"], ["data", "Data"], ["leaks", "Leaked credentials"]];
  const PANES = {inbox: ["tasks", "operator"], match: ["tasks", "match"], audit: ["stream", "audit"]};
  const MOVED = {radio: ["radio", null], rules: ["rules", null], schedules: ["rules", "schedules"]};
  const MOVED_LEAVES = {"rules/queue": ["tasks", "queue"]};
  const OLD = {graph: ["agents", "orbit"], tree: ["artifacts", "tree"]};
  const VIEWS = [["orbit", "Orbit"], ["chord", "Chord"], ["swimlane", "Swimlane"], ["tree", "Tree"], ["3d", "3D"]];
  const TASK_VIEWS = [["list", "List"], ["board", "Board"], ["rasci", "RASCI"], ["gantt", "Gantt"], ["burn", "Burndown and burnup"], ["graph", "Dependency graph"], ["repos", "Repo × status"], ["3d", "3D"], ["queue", "Queue"]];
  const OWN = {agents: [["hierarchy", "Hierarchy"]], artifacts: [["packages", "Packages"]]};
  const ICONS = {
    home: "bi-house-door", stream: "bi-activity", inbox: "bi-inbox", rules: "bi-card-checklist", radio: "bi-broadcast-pin", agents: "bi-people", artifacts: "bi-git", tasks: "bi-list-check",
    orbit: "bi-globe2", chord: "bi-bezier2", swimlane: "bi-bar-chart-steps", tree: "bi-diagram-3", "3d": "bi-badge-3d", hierarchy: "bi-diagram-2", packages: "bi-box-seam",
    list: "bi-list-task", board: "bi-kanban", rasci: "bi-grid-3x3", gantt: "bi-calendar-range", burn: "bi-graph-down-arrow", graph: "bi-share", repos: "bi-table", queue: "bi-hourglass-split",
    resources: "bi-speedometer2", match: "bi-stack", audit: "bi-journal-check", data: "bi-database", leaks: "bi-key", harbour: "bi-water",
  };
  const AUDIT = "audit";
  const HARBOUR_QUEUE = "queue";
  const STREAM_VIEWS = [["all", "All", "bi-collection"], ["fuer-dich", "For you", "bi-person-check"], ["funk", "Radio", "bi-broadcast"], ["arbeit", "Work", "bi-briefcase"], ["transkripte", "Transcripts", "bi-chat-left-text"]];
  const RULE_SECTIONS = [["signed", "Hub rules", "bi-shield-check"], ["skips", "GitHub skip rules", "bi-github"], ["dialogs", "Undo, dialogs and review", "bi-sliders"], ["settings", "Settings files", "bi-file-earmark-code"], ["patterns", "Never granted", "bi-slash-circle"], ["groups", "Agent groups", "bi-people"], ["limits", "Limits", "bi-distribute-vertical"], ["sets", "Rule sets", "bi-collection"], ["routing", "Routing", "bi-signpost-split"]];
  const CONTROL_VIEWS = [["overview", "Overview", "bi-grid"], ["tools", "Tools", "bi-plug"], ["rules", "Rules", "bi-shield-lock", RULE_SECTIONS], ["schedules", "Schedules", "bi-clock"], ["models", "Models", "bi-cpu"], ["agents", "Agents", "bi-robot"], ["notes", "Notes", "bi-journal-text"], ["circles", "Circles", "bi-people"], ["diffs", "Diffs", "bi-file-diff"], ["keys", "Keys", "bi-keyboard"], ["machine", "Machine", "bi-thermometer-sun"], ["strip", "Strip", "bi-segmented-nav"]];
  const RESOURCE_VIEWS = [["overview", "Overview", "bi-graph-up"], ["machine", "Machine", "bi-thermometer-half"], ["daily", "Per agent", "bi-calendar3"]];
  const LEAF_FIRST = ["resources"];
  const iconed = (views) => views.map(([id, label]) => [id, label, ICONS[id]]);
  const SUB_VIEWS = {
    stream: [...STREAM_VIEWS, [AUDIT, "Audit", ICONS[AUDIT]]],
    rules: CONTROL_VIEWS,
    agents: iconed([...VIEWS, ...OWN.agents]),
    artifacts: iconed([...VIEWS, ...OWN.artifacts]),
    tasks: iconed([["match", "Match"], ...TASK_VIEWS]),
    resources: RESOURCE_VIEWS,
    harbour: [["bay", "Bay", ICONS.harbour], ["galaxy", "Galaxy", "bi-stars"], ["island", "Island", "bi-globe-americas"], [HARBOUR_QUEUE, "Crane queue", ICONS.queue]],
  };
  const MAX_DEPTH = 4;
  const SEP = "/";
  const PAGE_CHROME = 360;
  const PAGE_ROW = 40;
  const PAGE_MIN = 4;
  const childrenOf = (entry) => entry[3] || [];
  const split = (view) => (view ? String(view).split(SEP) : []);
  const paneOf = (tab, id) => Object.keys(PANES).find((screen) => PANES[screen][0] === tab && PANES[screen][1] === id) || null;
  const viewsOf = (screen) => (SUB_VIEWS[screen] || []).filter(([id]) => !paneOf(screen, id)).map(([id, label]) => [id, label]);

  /**
   * @param {string} tab a tab id of TABS.
   * @param {string[]} path the ids from the tab's first level down.
   * @param {Object} registry tab id to [id, label, icon, children] entries.
   * @returns {Array[]|null} the entries below the path, [] under a leaf, null for a path the registry does not hold.
   */
  function entriesAt(tab, path, registry) {
    let entries = registry[tab] || [];
    for (const id of path) {
      const found = entries.find(([one]) => one === id);
      if (!found) {
        return null;
      }
      entries = childrenOf(found);
    }
    return entries;
  }

  const known = (screen, view, registry = SUB_VIEWS) => Boolean(view) && entriesAt(screen, split(view), registry) !== null;

  function firstLeaf(tab, path, registry) {
    const below = entriesAt(tab, path, registry);
    return below && below.length ? firstLeaf(tab, [...path, below[0][0]], registry) : path;
  }

  /**
   * @param {string} tab a tab id of TABS.
   * @param {string|null} view a sub-view path such as rules or rules/skips.
   * @param {Object} [registry] the registry of this module when left out.
   * @returns {string|null} the path of the first leaf at or below it, the view itself for a leaf; null for an empty
   * or unknown view.
   */
  const leafOf = (tab, view, registry = SUB_VIEWS) => (known(tab, view, registry) ? firstLeaf(tab, split(view), registry).join(SEP) : null);

  function leavesUnder(tab, above, registry) {
    return (entriesAt(tab, above, registry) || []).flatMap(([id, , , children]) => (children && children.length ? leavesUnder(tab, [...above, id], registry) : [[...above, id].join(SEP)]));
  }

  /**
   * @param {string} tab a tab id of TABS.
   * @param {Object} [registry] the registry of this module when left out.
   * @returns {string[]} every leaf path of the tab in registry order, depth first.
   */
  const leaves = (tab, registry = SUB_VIEWS) => leavesUnder(tab, [], registry);

  function tabOf(screen) {
    return Object.hasOwn(PANES, screen) ? PANES[screen][0] : screen;
  }

  function hashOf(screen, view) {
    if (Object.hasOwn(PANES, screen)) {
      return `#${PANES[screen].join("/")}`;
    }
    return view ? `#${screen}/${view}` : `#${screen}`;
  }

  /**
   * @param {string} tab a tab id of TABS.
   * @param {string|null} [above] the sub-view path whose children to list; the tab's first level when left out.
   * @param {Object} [registry] the registry of this module when left out.
   * @returns {Object[]} {id, label, icon, path, leaf, route, screen, view, filter} per child in registry order, [] under
   * a leaf, an unknown path or a tab without sub-views: path is the ids from the first level joined by /, leaf whether
   * it has no children, route its hash; screen and view are what go() opens, a pane's own screen without a view; filter names the Stream view whose filter
   * a Stream sub-view other than Audit sets, else null.
   */
  function subViews(tab, above = null, registry = SUB_VIEWS) {
    const parent = split(above);
    return (entriesAt(tab, parent, registry) || []).map(([id, label, icon, children]) => {
      const path = [...parent, id].join(SEP);
      const stream = tab === "stream";
      const pane = paneOf(tab, path);
      const filter = stream && !pane ? id : null;
      const screen = pane || tab;
      return {id, label, icon, path, leaf: !(children && children.length), route: stream ? `#stream/${id}` : hashOf(screen, path), screen, view: stream || pane ? null : path, filter};
    });
  }

  /**
   * @param {string} tab a tab id of TABS.
   * @param {string|null} view the sub-view path the rows lead to; "" or null for the first level alone.
   * @param {Object} [registry] the registry of this module when left out.
   * @returns {Object[]} one attached row per level from the first level down, at most MAX_DEPTH - 1: {above, current,
   * entries}, above the path of the row's parent, current the id the view picks in the row ("" for none) and entries
   * the subViews() of the row; a view with children ends in the row of its children.
   */
  function trail(tab, view, registry = SUB_VIEWS) {
    const path = split(view);
    const rows = [];
    for (let depth = 0; depth <= path.length && depth < MAX_DEPTH - 1; depth += 1) {
      const above = path.slice(0, depth).join(SEP);
      const entries = subViews(tab, above || null, registry);
      if (!entries.length) {
        break;
      }
      rows.push({above, current: path[depth] || "", entries});
    }
    return rows;
  }

  function problemsOf(prefix, entries, level) {
    return entries.flatMap(([id, label, icon, children], at) => [
      id ? null : `${prefix}[${at}]: no id`,
      label ? null : `${prefix}/${id}: no label`,
      typeof icon === "string" && icon.startsWith("bi-") ? null : `${prefix}/${id}: no icon`,
      entries.findIndex(([other]) => other === id) === at ? null : `${prefix}/${id}: listed twice`,
      children && children.length && level >= MAX_DEPTH ? `${prefix}/${id}: deeper than ${MAX_DEPTH} levels` : null,
    ].filter(Boolean).concat(children && children.length ? problemsOf(`${prefix}/${id}`, children, level + 1) : []));
  }

  /**
   * @param {Object} [registry] tab id to [id, label, icon, children] entries, children the same shape one level down;
   * the registry of this module when left out.
   * @returns {string[]} one line per entry without an id, a label or a bi- icon, per id listed twice among its siblings
   * and per entry whose children would sit deeper than MAX_DEPTH levels, the tab being level 1; empty when every
   * sub-view can be drawn.
   */
  function subViewProblems(registry = SUB_VIEWS) {
    return Object.entries(registry).flatMap(([tab, entries]) => problemsOf(tab, entries, 2));
  }

  /**
   * @param {number} height the window height in CSS pixels.
   * @returns {number} how many list rows a leaf page shows at once, at least PAGE_MIN.
   */
  const pageSize = (height) => Math.max(PAGE_MIN, Math.floor((Number(height) - PAGE_CHROME) / PAGE_ROW));

  /**
   * @param {number} count how many entries the list holds.
   * @param {number} size how many entries one page shows.
   * @param {number} at the page asked for, counted from 0.
   * @returns {Object} {page, pages, start, end}: the page clamped into the list, the page count (at least 1) and the
   * slice of the entries it shows.
   */
  function pageOf(count, size, at) {
    const pages = Math.max(1, Math.ceil(count / size));
    const page = Math.min(Math.max(0, Math.trunc(at) || 0), pages - 1);
    return {page, pages, start: page * size, end: Math.min(count, (page + 1) * size)};
  }

  /**
   * @param hash - the location hash, optionally ending in ?open=<kind>:<id>, a Home pin key the screen opens.
   * @param pinned - how many pins Home holds; an empty hash opens Home once it holds one, else Stream.
   * @returns {screen, view, redirect}, plus open, the pin key, when the hash names one, q, the Tasks filter
   * of a ?q= (128), and filter, the Stream view a #stream/<view> sets (253); a hash with open redirects to itself
   * without it, its q kept; a leaf of MOVED_LEAVES redirects to its new place, #rules/queue to #tasks/queue (316).
   */
  function route(hash, pinned) {
    const [path, query] = String(hash).replace(/^#/, "").split("?");
    const params = new URLSearchParams(query || "");
    const found = params.has("q") ? {...place(path, pinned), q: params.get("q")} : place(path, pinned);
    const open = params.get("open");
    const kept = params.has("q") ? `?q=${encodeURIComponent(params.get("q"))}` : "";
    return open ? {...found, open, redirect: found.redirect || `#${path}${kept}`} : found;
  }

  /**
   * @param {string} tab a tab id of TABS other than Stream.
   * @param {string[]} rest the hash segments after the tab.
   * @returns {Object} {screen, view, redirect}: view the deepest known path, an unknown first segment giving null;
   * a path that stops above a leaf goes on to its first leaf and redirects there, so an old hash such as #rules/rules
   * lands on #rules/rules/signed; a bare tab of LEAF_FIRST, such as #resources, redirects to its first leaf.
   */
  function tabPlace(tab, rest) {
    if (!rest.filter(Boolean).length && LEAF_FIRST.includes(tab)) {
      const leaf = firstLeaf(tab, [], SUB_VIEWS).join(SEP);
      return {screen: tab, view: leaf, redirect: hashOf(tab, leaf)};
    }
    if (!known(tab, rest[0])) {
      return {screen: tab, view: null, redirect: null};
    }
    const path = [];
    for (const id of rest) {
      if (entriesAt(tab, [...path, id], SUB_VIEWS) === null) {
        break;
      }
      path.push(id);
    }
    const leaf = firstLeaf(tab, path, SUB_VIEWS);
    const view = leaf.join(SEP);
    return {screen: tab, view, redirect: leaf.length > path.length ? hashOf(tab, view) : null};
  }

  function place(path, pinned) {
    const [head, ...rest] = decodeURIComponent(path).split("/");
    const sub = rest[0];
    if (!head && pinned > 0) {
      return {screen: "home", view: null, redirect: "#home"};
    }
    if (head === "stream" && Object.hasOwn(MOVED, sub)) {
      const [screen, view] = MOVED[sub];
      return {screen, view, redirect: hashOf(screen, view)};
    }
    if (head === "stream" && STREAM_VIEWS.some(([id]) => id === sub)) {
      return {screen: "stream", view: null, redirect: "#stream", filter: sub};
    }
    const pane = paneOf(head, sub);
    if (pane || (head === "stream" && sub === "inbox")) {
      return {screen: pane || "inbox", view: null, redirect: pane ? null : hashOf("inbox", null)};
    }
    if (Object.hasOwn(OLD, head)) {
      const [screen, fallback] = OLD[head];
      const view = known(screen, sub) ? sub : fallback;
      return {screen, view, redirect: hashOf(screen, view)};
    }
    if (Object.hasOwn(MOVED_LEAVES, `${head}/${sub}`)) {
      const [screen, view] = MOVED_LEAVES[`${head}/${sub}`];
      return {screen, view, redirect: hashOf(screen, view)};
    }
    if (TABS.some(([id]) => id === head) && head !== "stream") {
      return tabPlace(head, rest);
    }
    return {screen: "stream", view: null, redirect: null};
  }

  return {TABS, PANES, VIEWS, TASK_VIEWS, ICONS, HARBOUR_QUEUE, MAX_DEPTH, viewsOf, subViews, trail, leaves, leafOf, subViewProblems, pageSize, pageOf, route, hashOf, tabOf};
})();
if (typeof module === "object" && module.exports) {
  module.exports = Nav;
}
