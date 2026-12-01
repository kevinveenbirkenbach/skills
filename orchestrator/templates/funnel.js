const Funnel = (() => {
  "use strict";
  const PATH = "funnel.widgets";
  const KINDS = [["show", "Show"], ["legend", "Legend"], ["columns", "Columns"]];
  const SVG = "http://www.w3.org/2000/svg";
  const registry = new Map();
  const buttons = new Set();
  const spans = new WeakMap();

  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) {
      if (value !== null && value !== undefined && value !== false) {
        node.setAttribute(key, value === true ? "" : String(value));
      }
    }
    for (const child of children.flat()) {
      if (child !== null && child !== undefined) {
        node.append(child);
      }
    }
    return node;
  }

  function glyph(name) {
    const svg = document.createElementNS(SVG, "svg");
    svg.setAttribute("class", "bi");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("focusable", "false");
    const use = document.createElementNS(SVG, "use");
    use.setAttribute("href", `#${name}`);
    svg.append(use);
    return svg;
  }

  /**
   * @param widget - a widget key: a panel id such as tasks/match, or the pin key kind:id of a Home tile.
   * @param kind - a section kind: show, legend or columns.
   * @returns the ids of the section's items the view store holds as flipped from their default for this widget.
   */
  function flipped(widget, kind) {
    const own = ViewStore.get(PATH)[widget];
    return new Set(own && Array.isArray(own[kind]) ? own[kind] : []);
  }

  function withIds(all, widget, kind, ids) {
    const own = {...(all[widget] || {})};
    if (ids.length) {
      own[kind] = ids;
    } else {
      delete own[kind];
    }
    const next = {...all};
    if (Object.keys(own).length) {
      next[widget] = own;
    } else {
      delete next[widget];
    }
    return next;
  }

  /**
   * @param widget - a widget key.
   * @param kind - a section kind.
   * @param id - the item to store.
   * @param wanted - true to store it as flipped from its default, false to drop it.
   * @returns the promise ViewStore.update gives.
   */
  function flip(widget, kind, id, wanted) {
    return ViewStore.update(PATH, (all) => {
      const list = ((all[widget] || {})[kind] || []).filter((one) => one !== id);
      return withIds(all, widget, kind, wanted ? [...list, id] : list);
    });
  }

  /**
   * Registers one section of a widget's funnel menu; a second call for the same widget, kind and id replaces the first.
   * Buttons repaint on the next Funnel.paint(), which the page's mutation observer runs.
   * @param widget - the widget key: its panel id on a page, the pin key kind:id on a Home tile; each widget keeps its
   * own state.
   * @param spec - {kind, items, onChange, name, id, warn}:
   *   kind - "show" (filters: sources, labels, kinds, states), "legend" (series on or off) or "columns" (table columns).
   *   items - () => [{id, label, group, count, tone, hint, on, fallback, switch}], read each time the menu draws:
   *     id - the item's id, A-Z, a-z, 0-9 and :_./- only when the funnel stores it;
   *     label - its text; group - an optional subtitle it is listed under; count - an optional number shown beside it;
   *     tone - optional classes colouring its swatch as a legend chip; hint - an optional tooltip;
   *     on - true or false when the caller keeps the state itself; left out, the funnel keeps it per widget in the
   *     view store under funnel.widgets;
   *     fallback - its default state, true unless given as false;
   *     switch - true for a setting rather than a filter: it neither counts as an active filter nor resets on Show all.
   *   onChange - optional (id, on) => void, called after a click or Show all sets an item; a caller-kept item changes
   *     only through it, a stored one also redraws through ViewStore.on("funnel").
   *   name - optional widget title, shown when the top bar funnel lists several widgets.
   *   id - optional, tells apart several sections of one kind on a widget, such as the GitHub owners beside the Match
   *     kinds; they list as one section, in the order they were first registered.
   *   warn - optional () => how many items waiting on the operator its filters hide now; above 0 the button turns
   *     amber and shows that number instead of the filter count.
   * @returns a function that removes this section again.
   */
  function section(widget, spec) {
    if (!KINDS.some(([kind]) => kind === spec.kind)) {
      throw new Error(`a funnel section must be show, legend or columns, not ${spec.kind}`);
    }
    if (typeof spec.items !== "function") {
      throw new Error("a funnel section needs items, a function returning its items");
    }
    const own = registry.get(widget) || new Map();
    const slot = `${spec.kind}/${spec.id || ""}`;
    own.set(slot, spec);
    registry.set(widget, own);
    return () => {
      if (own.get(slot) === spec) {
        own.delete(slot);
      }
      if (!own.size && registry.get(widget) === own) {
        registry.delete(widget);
      }
    };
  }

  const specsOf = (widget, kind) => [...(registry.get(widget) || new Map()).values()].filter((spec) => spec.kind === kind);

  /**
   * @param widget - a widget key.
   * @param kind - a section kind.
   * @returns the items of the widget's sections of that kind with fallback, on, own (true when the caller keeps the
   * state) and spec (the section that listed it) resolved.
   */
  function itemsOf(widget, kind) {
    const off = flipped(widget, kind);
    return specsOf(widget, kind).flatMap((spec) => spec.items().map((item) => {
      const fallback = item.fallback !== false;
      const own = typeof item.on === "boolean";
      return {...item, fallback, own, spec, on: own ? item.on : off.has(item.id) !== fallback};
    }));
  }

  const active = (item) => !item.switch && item.on !== item.fallback;
  const sectionsOf = (widget) => KINDS.map(([kind, title]) => ({kind, title, items: itemsOf(widget, kind)})).filter((part) => part.items.length);
  const has = (widget) => sectionsOf(widget).length > 0;

  /**
   * @param widgets - widget keys.
   * @returns how many filters are active over them: items, switches aside, that differ from their default.
   */
  const count = (widgets) => widgets.reduce((sum, widget) => sum + sectionsOf(widget).reduce((inner, part) => inner + part.items.filter(active).length, 0), 0);

  /**
   * @param widgets - widget keys.
   * @returns how many items waiting on the operator their sections' filters hide now, summed over each warn().
   */
  const warned = (widgets) => widgets.reduce((sum, widget) => sum + [...(registry.get(widget) || new Map()).values()].reduce((inner, spec) => inner + (spec.warn ? spec.warn() : 0), 0), 0);

  function toggle(widget, kind, item) {
    const on = !item.on;
    if (!item.own) {
      flip(widget, kind, item.id, on !== item.fallback);
    }
    if (item.spec.onChange) {
      item.spec.onChange(item.id, on);
    }
    paint();
  }

  /**
   * @param widgets - widget keys.
   * Sets every active filter of theirs back to its default in one view-store change per section; switches stay.
   */
  function showAll(widgets) {
    for (const widget of widgets) {
      for (const part of sectionsOf(widget)) {
        const reset = part.items.filter(active);
        const stored = reset.filter((item) => !item.own).map((item) => item.id);
        if (stored.length) {
          ViewStore.update(PATH, (all) => withIds(all, widget, part.kind, ((all[widget] || {})[part.kind] || []).filter((id) => !stored.includes(id))));
        }
        reset.filter((item) => item.spec.onChange).forEach((item) => item.spec.onChange(item.id, item.fallback));
      }
    }
    paint();
  }

  function nameOf(widget) {
    const named = [...(registry.get(widget) || new Map()).values()].find((spec) => spec.name);
    return named ? named.name : widget;
  }

  function hintOf(item) {
    if (item.hint) {
      return item.hint;
    }
    if (item.switch) {
      return `${item.label}: ${item.on ? "on, a click switches it off" : "off, a click switches it on"}`;
    }
    return `${item.label}: ${item.on ? "shown, a click hides it" : "hidden, a click shows it"}`;
  }

  function itemNode(widget, kind, item) {
    const classes = ["funnel-item", item.switch ? "funnel-switch" : "", item.tone ? `legend-chip ${item.tone}` : "chip"].filter(Boolean).join(" ");
    const node = el("button", {type: "button", class: classes, "data-funnel-widget": widget, "data-section": kind, "data-funnel-item": item.id, "aria-pressed": String(item.on), title: hintOf(item)},
      item.switch ? glyph(item.on ? "bi-toggle-on" : "bi-toggle-off") : null, el("span", {class: "funnel-word"}, item.label),
      typeof item.count === "number" ? el("span", {class: "funnel-item-count"}, String(item.count)) : null);
    node.addEventListener("click", () => toggle(widget, kind, item));
    return node;
  }

  function sectionNode(widget, part) {
    const groups = [];
    for (const item of part.items) {
      const group = item.group || "";
      const found = groups.find(([name]) => name === group);
      if (found) {
        found[1].push(item);
      } else {
        groups.push([group, [item]]);
      }
    }
    return el("section", {class: "funnel-section", "data-section": part.kind, "data-funnel-widget": widget, "aria-label": part.title},
      el("h4", {class: "funnel-title"}, part.title),
      groups.map(([group, items]) => el("div", {class: "funnel-group", role: "group", "aria-label": group || part.title},
        group ? el("span", {class: "funnel-group-title"}, group) : null, items.map((item) => itemNode(widget, part.kind, item)))));
  }

  const signature = (widgets) => JSON.stringify(widgets.map((widget) => [widget, sectionsOf(widget).map((part) => [part.kind, part.items.map((item) => [item.id, item.label, item.on, item.count, item.group, item.tone])])]));

  function viewNodes(widgets) {
    const many = widgets.length > 1;
    const all = el("button", {type: "button", class: "btn small soft funnel-all", title: "Show all: every filter of this menu back to its default"}, glyph("bi-eye"), "Show all");
    all.disabled = !count(widgets);
    all.addEventListener("click", () => showAll(widgets));
    const parts = widgets.flatMap((widget) => [many ? el("p", {class: "funnel-widget"}, nameOf(widget)) : null, ...sectionsOf(widget).map((part) => sectionNode(widget, part))]);
    return widgets.length ? [...parts.filter(Boolean), all] : [];
  }

  const FOCUS_KEYS = ["data-funnel-item", "data-pick", "data-cat", "data-find"];

  function focusKey(box) {
    const focused = box.contains(document.activeElement) ? document.activeElement : null;
    const name = focused ? FOCUS_KEYS.find((key) => focused.hasAttribute(key)) : null;
    return name ? [name, focused.getAttribute(name), focused.getAttribute("data-funnel-widget"), focused.getAttribute("data-section")] : null;
  }

  function refocus(box, again) {
    const twin = again ? [...box.querySelectorAll(`[${again[0]}]`)].find((node) => node.getAttribute(again[0]) === again[1] && node.getAttribute("data-funnel-widget") === again[2] && node.getAttribute("data-section") === again[3]) : null;
    if (twin) {
      twin.focus({preventScroll: true});
    }
  }

  function fill(entry, widgets) {
    if (entry.panes) {
      fillPanes(entry, widgets);
      return;
    }
    const sig = signature(widgets);
    if (entry.sig === sig) {
      return;
    }
    entry.sig = sig;
    const again = focusKey(entry.box);
    const nodes = viewNodes(widgets);
    entry.box.replaceChildren(...(nodes.length ? nodes : [el("p", {class: "muted"}, "Nothing to filter here.")]));
    refocus(entry.box, again);
  }

  const VIEW_CAT = "view";

  /**
   * @param entry - a button made with panes.
   * @param widgets - its widget keys with a section.
   * @returns the categories of its left pane: the general ones of panes.general(), then "This view" while the view
   * holds sections or panes.extra() gives a node.
   */
  function categoriesOf(entry, widgets) {
    const extra = entry.panes.extra ? entry.panes.extra() : null;
    const view = widgets.length || extra ? [{id: VIEW_CAT, label: "This view", glyph: "bi-sliders", count: count(widgets), draw: () => [extra, ...viewNodes(widgets)].filter(Boolean)}] : [];
    return [...entry.panes.general(), ...view];
  }

  function findIn(pane, text) {
    const words = text.trim().toLowerCase();
    for (const row of pane.querySelectorAll("[data-find]")) {
      row.hidden = Boolean(words) && !row.getAttribute("data-find").includes(words);
    }
  }

  /**
   * Draws the two-pane panel of requirement 156: the categories on the left, the picked one's options on the right;
   * a pick changes only the right pane. Agents and Repository carry a search field, kept across redraws. It draws
   * while shut too, and keeps the This view pane drawn but idle under another pick: pressKey() and the view code find
   * the view's controls only in the page.
   */
  function fillPanes(entry, widgets) {
    const cats = categoriesOf(entry, widgets);
    const sig = JSON.stringify([signature(widgets), entry.panes.sig(), entry.cat, cats.map((cat) => [cat.id, cat.count])]);
    if (entry.sig === sig) {
      return;
    }
    entry.sig = sig;
    const picked = cats.find((cat) => cat.id === entry.cat) || cats[0];
    entry.cat = picked ? picked.id : "";
    const again = focusKey(entry.box);
    const tabs = cats.map((cat) => {
      const tab = el("button", {type: "button", role: "tab", class: "funnel-cat", "data-cat": cat.id, "aria-selected": String(cat === picked), title: cat.label},
        glyph(cat.glyph), el("span", {class: "funnel-word"}, cat.label), cat.count ? el("span", {class: "funnel-item-count"}, String(cat.count)) : null);
      tab.addEventListener("click", () => {
        entry.cat = cat.id;
        fillPanes(entry, widgets);
      });
      return tab;
    });
    const pane = el("div", {class: "funnel-pane", role: "tabpanel", "data-cat": entry.cat, "aria-label": picked ? picked.label : entry.label});
    if (picked && picked.search) {
      const find = el("input", {type: "search", class: "field funnel-find", "data-find-field": entry.cat, placeholder: `Search ${picked.label.toLowerCase()}`, "aria-label": `Search ${picked.label}`, "data-no-history": "a narrowing search of one filter list"});
      find.value = entry.finds[entry.cat] || "";
      find.addEventListener("input", () => {
        entry.finds[entry.cat] = find.value;
        findIn(pane, find.value);
      });
      pane.append(find);
    }
    const body = picked ? picked.draw() : [];
    pane.append(...(body.length ? body : [el("p", {class: "muted"}, "Nothing to filter here.")]));
    findIn(pane, entry.finds[entry.cat] || "");
    const view = cats.find((cat) => cat.id === VIEW_CAT);
    const idle = view && view !== picked ? el("div", {class: "funnel-pane", role: "tabpanel", "data-cat": VIEW_CAT, "data-idle": "", "aria-label": view.label}, view.draw()) : null;
    const close = el("button", {type: "button", class: "btn small ghost icon-only funnel-close", "aria-label": "Close the filter", title: "Close the filter"}, glyph("bi-x-lg"));
    close.addEventListener("click", () => {
      entry.root.open = false;
      entry.summary.focus({preventScroll: true});
    });
    const head = el("div", {class: "funnel-head"}, el("strong", {}, entry.label), el("span", {class: "spacer"}), entry.panes.reset ? resetButton(entry) : null, close);
    const typing = document.activeElement && document.activeElement.hasAttribute && document.activeElement.hasAttribute("data-find-field") && entry.box.contains(document.activeElement);
    entry.box.replaceChildren(head, el("div", {class: "funnel-cats", role: "tablist", "aria-orientation": "vertical", "aria-label": "Filter categories"}, tabs), pane, ...(idle ? [idle] : []));
    if (typing) {
      const field = pane.querySelector("[data-find-field]");
      field.focus({preventScroll: true});
      field.setSelectionRange(field.value.length, field.value.length);
    } else {
      refocus(entry.box, again);
    }
  }

  function resetButton(entry) {
    const reset = el("button", {type: "button", class: "btn small soft funnel-reset", title: "Clear: the shared filter back to every task, in every view"}, glyph("bi-x-circle"), "Clear");
    reset.disabled = !entry.panes.active();
    reset.addEventListener("click", () => entry.panes.reset());
    return reset;
  }

  function setText(node, text) {
    if (node.textContent !== text) {
      node.textContent = text;
    }
  }

  function setAttr(node, name, value) {
    if (node.getAttribute(name) !== value) {
      node.setAttribute(name, value);
    }
  }

  function paintOne(entry) {
    const widgets = entry.widgets().filter(has);
    const total = count(widgets) + (entry.panes ? entry.panes.active() : 0);
    const waits = warned(widgets);
    const shown = waits || total;
    const empty = !entry.panes && !widgets.length;
    if (entry.root.hidden !== empty) {
      entry.root.hidden = empty;
    }
    setText(entry.count, shown ? String(shown) : "");
    if (entry.count.hidden !== !shown) {
      entry.count.hidden = !shown;
    }
    setAttr(entry.root, "data-active", String(total));
    setAttr(entry.root, "data-warn", String(waits));
    const filters = total ? `${total} ${total === 1 ? "filter" : "filters"} active` : "";
    const hidden = waits ? `${waits} waiting ${waits === 1 ? "card" : "cards"} hidden by your filter` : "";
    setAttr(entry.summary, "title", `${entry.label}: ${[hidden, filters, entry.panes ? "the shared filter and the options of this view" : "Show, Legend and Columns"].filter(Boolean).join("; ")}`);
    if (entry.root.open || entry.panes) {
      fill(entry, widgets);
    } else {
      entry.sig = "";
    }
  }

  /**
   * Repaints every funnel button in the page: its count, its tooltip and, while open or a filter panel, its menu; a button that left
   * the page is forgotten.
   */
  function paint() {
    for (const entry of [...buttons]) {
      if (entry.root.isConnected) {
        entry.seen = true;
        paintOne(entry);
      } else if (entry.seen) {
        buttons.delete(entry);
      }
    }
  }

  /**
   * @param widgets - () => the widget keys the button filters: one for a widget head, those of the current page for
   * the top bar.
   * @param label - its accessible name, such as "Filter Match".
   * @param key - its data-funnel value, the widget key of a widget head or "page" for the top bar.
   * @param panes - optional, makes it the two-pane filter panel of a task view (requirement 156):
   *   general - () => [{id, label, glyph, count, search, draw}], the shared filter's categories; draw() gives the right
   *     pane's nodes, search adds a search field over its [data-find] rows;
   *   extra - optional () => a node of view options listed first under "This view", or null;
   *   sig - () => a string that changes whenever a general category would draw differently;
   *   active - () => how many general filters are set, added to the button's count;
   *   reset - optional () => void, clears the general filters behind the panel's Clear button.
   * @returns a details.menu whose summary shows the funnel with the active filter count and whose box lists the
   * Show, Legend and Columns sections of those widgets, then Show all; hidden while none of them has a section and
   * no panes are given.
   */
  function button(widgets, label, key, panes = null) {
    const count = el("span", {class: "funnel-count", "aria-hidden": "true"});
    const summary = el("summary", {class: "btn small ghost funnel-btn", "aria-label": label, title: label}, glyph("bi-funnel"), count);
    const box = el("div", {class: `menu-box end funnel-box${panes ? " funnel-panes" : ""}`, role: "group", "aria-label": label});
    const root = el("details", {class: `menu funnel${panes ? " funnel-panel" : ""}`, "data-funnel": key}, summary, box);
    const entry = {root, summary, count, box, widgets, label, panes, cat: "", finds: {}, sig: "", seen: false};
    root.addEventListener("toggle", () => paintOne(entry));
    root.addEventListener("pointerdown", (event) => event.stopPropagation());
    buttons.add(entry);
    paintOne(entry);
    return root;
  }

  /**
   * @param key - the data-funnel value of a button in the page.
   * @param cat - the category a two-pane panel opens on, VIEW_CAT with its widget's sections unless given.
   * @returns whether such a button was found; the first one in the page opens and takes the focus.
   */
  function open(key, cat = "") {
    const entry = [...buttons].find((one) => one.root.isConnected && one.root.getAttribute("data-funnel") === key && !one.root.hidden);
    if (!entry) {
      return false;
    }
    if (entry.panes) {
      entry.cat = cat || VIEW_CAT;
      entry.sig = "";
    }
    entry.root.open = true;
    paintOne(entry);
    entry.summary.focus({preventScroll: true});
    return true;
  }

  /**
   * @param table - a freshly drawn table: its first row of heads and every row below line up with keys.
   * @param keys - the column key of each column, in order.
   * @param hidden - the keys of the columns to hide.
   * Hides each cell whose columns are all hidden and narrows a cell spanning several columns to those still shown.
   */
  function hideColumns(table, keys, hidden) {
    for (const row of table.rows) {
      let at = 0;
      for (const cell of row.cells) {
        if (!spans.has(cell)) {
          spans.set(cell, cell.colSpan || 1);
        }
        const width = spans.get(cell);
        const shown = keys.slice(at, at + width).filter((key) => !hidden.has(key)).length;
        cell.hidden = shown === 0;
        if (width > 1) {
          cell.colSpan = Math.max(1, shown);
        }
        at += width;
      }
    }
  }

  function boot() {
    ViewStore.on("funnel", paint);
  }

  return {PATH, KINDS, VIEW_CAT, section, flipped, flip, count, warned, showAll, has, items: itemsOf, button, open, paint, hideColumns, boot};
})();
if (typeof module === "object" && module.exports) {
  module.exports = Funnel;
}
