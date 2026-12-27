const ContextMenu = (() => {
  "use strict";
  const GROUPS = [
    {id: "object", title: "Actions", icon: "bi-lightning-charge", danger: false},
    {id: "navigate", title: "Go to", icon: "bi-box-arrow-up-right", danger: false},
    {id: "view", title: "View and filter", icon: "bi-funnel", danger: false},
    {id: "share", title: "Share and copy", icon: "bi-clipboard", danger: false},
    {id: "danger", title: "Dangerous", icon: "bi-exclamation-octagon", danger: true},
  ];
  const RECENT = {id: "recent", title: "Recent", icon: "bi-clock-history", danger: false};
  const IDS = GROUPS.map((group) => group.id);
  const RECENT_MAX = 3;
  const RADIAL_MAX = 8;
  const DEAD_ZONE = 0.35;
  const LONG_PRESS = 500;
  const MORE = "More …";

  /**
   * @param {Object} item a menu entry: {label, hint, run, group, checked, area, face, items}.
   * @param {string} scope the scope of the section the entry came in.
   * @param {string[]} views the section scopes whose entries change what a page shows.
   * @returns {string} the id of the entry's group of GROUPS: its own group when valid, "view" for a checkbox, a pin
   * area or an entry of a view scope, "navigate" for an agent face, else "object".
   */
  function groupOf(item, scope, views) {
    if (IDS.includes(item.group)) {
      return item.group;
    }
    if (typeof item.checked === "function" || item.area || views.includes(scope)) {
      return "view";
    }
    return item.face ? "navigate" : "object";
  }

  /**
   * @param {Object} item a menu entry.
   * @throws {Error} when an entry of its submenu holds a submenu itself: one submenu level at most.
   */
  function refuseDeep(item) {
    const deep = (item.items || []).find((child) => Array.isArray(child.items));
    if (deep) {
      throw new Error(`${item.label} › ${deep.label}: a submenu inside a submenu is refused`);
    }
  }

  /**
   * @param {Object[]} sections [{scope, title, items}], the menu's entries as their producers give them.
   * @param {Object} options {views, recent}: the view scopes of groupOf() and the labels used last for this object
   * type, newest first.
   * @returns {Object[]} [{id, title, icon, danger, items}]: up to RECENT_MAX recent entries first, none of them
   * dangerous, then the groups of
   * GROUPS in their fixed order with the dangerous one last, empty groups left out; each entry keeps its fields and
   * gains section (its section's scope), group and icon (its own, else its group's).
   * @throws {Error} on a submenu inside a submenu.
   */
  function build(sections, options) {
    const views = (options && options.views) || [];
    const recent = (options && options.recent) || [];
    const rows = sections.flatMap((section) => section.items.map((item) => {
      refuseDeep(item);
      const group = groupOf(item, section.scope, views);
      return {...item, section: section.scope, group, icon: item.icon || GROUPS.find((one) => one.id === group).icon};
    }));
    const top = recent.map((label) => rows.find((row) => row.label === label && row.group !== "danger")).filter(Boolean).slice(0, RECENT_MAX);
    const groups = GROUPS.map((group) => ({...group, items: rows.filter((row) => row.group === group.id)})).filter((group) => group.items.length);
    return [...(top.length ? [{...RECENT, items: top.map((row) => ({...row, recent: true}))}] : []), ...groups];
  }

  /**
   * @param {Object} item a menu entry.
   * @param {string} needle the lower-cased filter text.
   * @returns {Object|null} the entry when its label holds the text, an entry with a submenu narrowed to its matching
   * entries, or null.
   */
  function narrowed(item, needle) {
    if (item.label.toLowerCase().includes(needle)) {
      return item;
    }
    const kept = (item.items || []).filter((child) => child.label.toLowerCase().includes(needle));
    return kept.length ? {...item, items: kept} : null;
  }

  /**
   * @param {Object[]} groups what build() gives.
   * @param {string} text what the operator typed into the open menu.
   * @returns {Object[]} the groups with only the entries whose label holds the text, case ignored; empty groups left
   * out; every group for an empty text.
   */
  function filter(groups, text) {
    const needle = String(text || "").toLowerCase();
    if (!needle) {
      return groups;
    }
    return groups.map((group) => ({...group, items: group.items.map((item) => narrowed(item, needle)).filter(Boolean)})).filter((group) => group.items.length);
  }

  /**
   * @param {Object} store {kind: [label, ...]} as remember() leaves it, or anything stored before.
   * @param {string} kind the object type: task, agent, harbour, page, ...
   * @returns {string[]} the labels used last on that object type, newest first; [] for a malformed store.
   */
  function recentOf(store, kind) {
    const list = store && typeof store === "object" && !Array.isArray(store) ? store[kind] : null;
    return Array.isArray(list) ? list.filter((label) => typeof label === "string").slice(0, RECENT_MAX) : [];
  }

  /**
   * @param {Object} store the stored recents.
   * @param {string} kind the object type the entry ran on.
   * @param {string} label the entry's label.
   * @returns {Object} a new store with the label first among that type's recents, at most RECENT_MAX.
   */
  function remember(store, kind, label) {
    const base = store && typeof store === "object" && !Array.isArray(store) ? store : {};
    return {...base, [kind]: [label, ...recentOf(base, kind).filter((one) => one !== label)].slice(0, RECENT_MAX)};
  }

  /**
   * @param {Object[]} groups what build() gives.
   * @returns {Object[]} the segments of the radial form, [{item, group, danger}] in the groups' order without a repeat
   * of a recent entry and without submenus: every entry while they fit RADIAL_MAX, else RADIAL_MAX - 1 of them and a
   * last segment {more: true} that opens the list form.
   */
  function radial(groups) {
    const seen = new Set();
    const flat = groups.flatMap((group) => group.items.map((item) => ({item, group: group.id, danger: group.danger}))).filter((segment) => {
      const fresh = !seen.has(segment.item.label) && !Array.isArray(segment.item.items);
      seen.add(segment.item.label);
      return fresh;
    });
    if (flat.length <= RADIAL_MAX) {
      return flat;
    }
    return [...flat.slice(0, RADIAL_MAX - 1), {item: {label: MORE, hint: "every entry as a list", icon: "bi-list"}, group: "navigate", danger: false, more: true}];
  }

  /**
   * @param {number} count how many segments the ring has.
   * @param {number} x the stick's horizontal axis, -1 (left) to 1 (right).
   * @param {number} y the stick's vertical axis, -1 (up) to 1 (down).
   * @returns {number} the index of the segment the stick points at, the first one at the top and the rest clockwise;
   * -1 inside the dead zone or for an empty ring.
   */
  function segmentAt(count, x, y) {
    if (!count || Math.hypot(x, y) < DEAD_ZONE) {
      return -1;
    }
    const turn = (Math.atan2(x, -y) + 2 * Math.PI) % (2 * Math.PI);
    return Math.round(turn / ((2 * Math.PI) / count)) % count;
  }

  return {GROUPS, RECENT, RECENT_MAX, RADIAL_MAX, LONG_PRESS, MORE, groupOf, build, filter, recentOf, remember, radial, segmentAt};
})();
if (typeof module === "object" && module.exports) {
  module.exports = ContextMenu;
}
