const Nav = (() => {
  "use strict";
  const TABS = [["home", "Home"], ["stream", "Stream"], ["agents", "Agents"], ["artifacts", "Artifacts"], ["tasks", "Tasks"], ["resources", "Resources"]];
  const SUBS = {stream: [["rules", "Controls"]]};
  const PANES = {inbox: ["tasks", "operator"], match: ["tasks", "match"]};
  const VIEWS = [["orbit", "Orbit"], ["chord", "Chord"], ["swimlane", "Swimlane"], ["tree", "Tree"], ["3d", "3D"]];
  const TASK_VIEWS = [["list", "List"], ["board", "Board"], ["rasci", "RASCI"], ["gantt", "Gantt"], ["burn", "Burndown and burnup"], ["graph", "Dependency graph"], ["repos", "Repo × status"], ["3d", "3D"]];
  const OWN = {agents: [["hierarchy", "Hierarchy"]]};
  const ICONS = {
    home: "bi-house-door", stream: "bi-activity", inbox: "bi-inbox", rules: "bi-card-checklist", agents: "bi-people", artifacts: "bi-git", tasks: "bi-list-check",
    orbit: "bi-globe2", chord: "bi-bezier2", swimlane: "bi-bar-chart-steps", tree: "bi-diagram-3", "3d": "bi-badge-3d", hierarchy: "bi-diagram-2",
    list: "bi-list-task", board: "bi-kanban", rasci: "bi-grid-3x3", gantt: "bi-calendar-range", burn: "bi-graph-down-arrow", graph: "bi-share", repos: "bi-table",
    resources: "bi-speedometer2", match: "bi-stack",
  };
  const OLD = {graph: ["agents", "orbit"], tree: ["artifacts", "tree"]};
  const SCHEDULES = "schedules";
  const viewsOf = (screen) => (screen === "tasks" ? TASK_VIEWS : [...VIEWS, ...(OWN[screen] || [])]);
  const known = (screen, view) => viewsOf(screen).some(([id]) => id === view);

  function tabOf(screen) {
    return Object.hasOwn(PANES, screen) ? PANES[screen][0] : Object.keys(SUBS).find((tab) => SUBS[tab].some(([id]) => id === screen)) || screen;
  }

  function hashOf(screen, view) {
    if (screen === "rules" && view === SCHEDULES) {
      return `#stream/${SCHEDULES}`;
    }
    if (Object.hasOwn(PANES, screen)) {
      return `#${PANES[screen].join("/")}`;
    }
    return tabOf(screen) === screen ? (view ? `#${screen}/${view}` : `#${screen}`) : `#${tabOf(screen)}/${screen}`;
  }

  /**
   * @param hash - the location hash, optionally ending in ?open=<kind>:<id>, a Home pin key the screen opens.
   * @param pinned - how many pins Home holds; an empty hash opens Home once it holds one, else Stream.
   * @returns {screen, view, redirect, spot}, plus open, the pin key, when the hash names one, and q, the Tasks filter
   * of a ?q= (128); a hash with open redirects to itself without it, its q kept.
   */
  function route(hash, pinned) {
    const [path, query] = String(hash).replace(/^#/, "").split("?");
    const params = new URLSearchParams(query || "");
    const found = params.has("q") ? {...place(path, pinned), q: params.get("q")} : place(path, pinned);
    const open = params.get("open");
    const kept = params.has("q") ? `?q=${encodeURIComponent(params.get("q"))}` : "";
    return open ? {...found, open, redirect: found.redirect || `#${path}${kept}`} : found;
  }

  function place(path, pinned) {
    const [head, sub] = decodeURIComponent(path).split("/");
    if (!head && pinned > 0) {
      return {screen: "home", view: null, redirect: "#home"};
    }
    if (head === "stream" && sub === SCHEDULES) {
      return {screen: "rules", view: SCHEDULES, redirect: null};
    }
    if (head === "stream" && sub === "radio") {
      return {screen: "stream", view: null, redirect: "#stream", spot: true};
    }
    const pane = Object.keys(PANES).find((screen) => PANES[screen][0] === head && PANES[screen][1] === sub);
    if (pane || (head === "stream" && sub === "inbox")) {
      return {screen: pane || "inbox", view: null, redirect: pane ? null : hashOf("inbox", null)};
    }
    if (Object.hasOwn(OLD, head)) {
      const [screen, fallback] = OLD[head];
      const view = known(screen, sub) ? sub : fallback;
      return {screen, view, redirect: hashOf(screen, view)};
    }
    if (Object.hasOwn(SUBS, head) && SUBS[head].some(([id]) => id === sub)) {
      return {screen: sub, view: null, redirect: null};
    }
    if (TABS.some(([id]) => id === head) && head !== "stream") {
      return {screen: head, view: known(head, sub) ? sub : null, redirect: null};
    }
    return {screen: "stream", view: null, redirect: null};
  }

  return {TABS, SUBS, PANES, VIEWS, TASK_VIEWS, ICONS, viewsOf, route, hashOf, tabOf};
})();
if (typeof module === "object" && module.exports) {
  module.exports = Nav;
}
