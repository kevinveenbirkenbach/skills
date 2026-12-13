const Funnel = (() => {
  "use strict";
  const PATH = "funnel.widgets";
  const KINDS = [["show", "Show"], ["legend", "Legend"], ["columns", "Columns"]];
  const SVG = "http://www.w3.org/2000/svg";
  const VIEW_CAT = "view";
  const HERE = "here:";
  const registry = new Map();
  const pages = new Map();
  const anchors = new Map();
  const spans = new WeakMap();
  const shellOf = {entry: null};

  function el(tag, attrs, ...children) {
    if (Object.hasOwn(attrs, "style")) {
      throw new TypeError("el() refuses a style attribute, which the nonce CSP drops: pass a class a style sheet rule reads");
    }
    const node = document.createElement(tag);
    Object.entries(attrs).filter(([, value]) => value !== null && value !== undefined && value !== false).forEach(([key, value]) => node.setAttribute(key, value === true ? "" : String(value)));
    children.flat().filter((child) => child !== null && child !== undefined).forEach((child) => node.append(child));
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
   * Registers one section of a widget's filters; a second call for the same widget, kind and id replaces the first.
   * The one filter lists it under "This page" while the widget is on the page drawn now.
   * @param widget - the widget key: its panel id on a page, the pin key kind:id on a Home tile; each widget keeps its
   * own state.
   * @param spec - {kind, items, onChange, name, id, warn}:
   *   kind - "show" (filters: sources, labels, kinds, states), "legend" (series on or off) or "columns" (table columns).
   *   items - () => [{id, label, group, count, tone, hint, on, fallback, switch}], read each time the menu draws:
   *     id - the item's id, A-Z, a-z, 0-9 and :_./- only when the funnel stores it;
   *     label - its text; group - an optional subtitle it is listed under; count - an optional number shown beside it;
   *     tone - optional classes colouring its swatch as a legend chip; hint - an optional tooltip;
   *     swatch - an optional hue, drawn as the swatch of its card tint (266) before the label;
   *     on - true or false when the caller keeps the state itself; left out, the funnel keeps it per widget in the
   *     view store under funnel.widgets;
   *     fallback - its default state, true unless given as false;
   *     switch - true for a setting rather than a filter: it neither counts as an active filter nor resets on Show all.
   *   onChange - optional (id, on) => void, called after a click or Show all sets an item; a caller-kept item changes
   *     only through it, a stored one also redraws through ViewStore.on("funnel").
   *   name - optional widget title, shown when the page lists several widgets.
   *   id - optional, tells apart several sections of one kind on a widget, such as the GitHub owners beside the Match
   *     kinds; they list as one section, in the order they were first registered.
   *   warn - optional () => how many items waiting on the operator its filters hide now; above 0 the filter turns
   *     amber and its tooltip names them.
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

  /**
   * @param section - the page's id as the one filter's section() names it, such as match or tasks/queue.
   * @param entries - {key, name, widgets, cats, extra, active, reset, sig}:
   *   key - optional, tells apart several entries of one page;
   *   name - optional, the page's name in the group title "This page: <name>";
   *   widgets - optional () => widget keys whose Show, Legend and Columns sections list under the page;
   *   cats - optional () => the page's own categories, each {id, label, glyph, count, search, draw, off, bare} as
   *     the Everywhere ones;
   *   extra - optional () => a node of view options listed first under the page's sections, or null;
   *   active - optional () => how many of its own filters are set, added to the badge;
   *   reset - optional () => void, clears them with Clear;
   *   sig - optional () => a string that changes whenever its categories would draw differently.
   * @returns a function that removes them again.
   */
  function page(section, entries) {
    const own = pages.get(section) || new Map();
    const key = entries.key || "";
    own.set(key, entries);
    pages.set(section, own);
    return () => {
      if (own.get(key) === entries) {
        own.delete(key);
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

  function swatchOf(hue) {
    const swatch = el("span", {class: "tint-swatch", "aria-hidden": "true"});
    swatch.style.setProperty("--swatch-hue", String(hue));
    return swatch;
  }

  function itemNode(widget, kind, item) {
    const classes = ["funnel-item", item.switch ? "funnel-switch" : "", item.tone ? `legend-chip ${item.tone}` : "chip"].filter(Boolean).join(" ");
    const node = el("button", {type: "button", class: classes, "data-funnel-widget": widget, "data-section": kind, "data-funnel-item": item.id, "aria-pressed": String(item.on), title: hintOf(item)},
      item.switch ? glyph(item.on ? "bi-toggle-on" : "bi-toggle-off") : null, Number.isFinite(item.swatch) ? swatchOf(item.swatch) : null, el("span", {class: "funnel-word"}, item.label),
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
    const all = el("button", {type: "button", class: "btn small soft funnel-all", title: "Show all: every filter of this page back to its default"}, glyph("bi-eye"), "Show all");
    all.disabled = !count(widgets);
    all.addEventListener("click", () => showAll(widgets));
    const parts = widgets.flatMap((widget) => [many ? el("p", {class: "funnel-widget"}, nameOf(widget)) : null, ...sectionsOf(widget).map((part) => sectionNode(widget, part))]);
    return widgets.length ? [...parts.filter(Boolean), all] : [];
  }

  /**
   * @returns the entries the page drawn now adds: those page() registered for its section, then those of every
   * button() anchor still in the page.
   */
  function partsHere() {
    const entry = shellOf.entry;
    const listed = entry ? [...(pages.get(entry.spec.section().id) || new Map()).values()] : [];
    const anchored = [...anchors.values()].filter((one) => one.anchor.isConnected).map((one) => one.entries);
    return [...listed, ...anchored];
  }

  /**
   * @returns the widget keys of the page drawn now that hold a section: the shell's own widgets() and those its
   * entries name, each once.
   */
  function widgetsHere() {
    const entry = shellOf.entry;
    const keys = [...(entry ? entry.spec.widgets() : []), ...partsHere().flatMap((part) => (part.widgets ? part.widgets() : []))];
    return [...new Set(keys)].filter(has);
  }

  /**
   * @returns the page's name in "This page: <name>": the first one an entry registered, else the shell's section().
   */
  function sectionName() {
    const named = partsHere().find((part) => part.name);
    return named ? named.name : shellOf.entry.spec.section().name;
  }

  /**
   * @returns how many filters are active, everywhere and on the page drawn now: the badge of the one filter.
   */
  function activeNow() {
    const entry = shellOf.entry;
    if (!entry) {
      return 0;
    }
    const own = partsHere().reduce((sum, part) => sum + (part.active ? Number(part.active()) : 0), 0);
    return Number(entry.spec.active()) + own + count(widgetsHere());
  }

  /**
   * @param entry - the one filter.
   * @param widgets - the page's widget keys with a section.
   * @returns {everywhere, here, extras}: the Everywhere categories of spec.general(), then those of the page drawn now
   * (its sections as one category, its entries' own categories with their ids prefixed HERE) and the extras' nodes.
   */
  function categoriesOf(entry, widgets) {
    const parts = partsHere();
    const extras = parts.map((part) => (part.extra ? part.extra() : null)).filter(Boolean);
    const titles = KINDS.filter(([kind]) => widgets.some((widget) => specsOf(widget, kind).length)).map(([, title]) => title).join(", ");
    const view = widgets.length || extras.length ? [{id: VIEW_CAT, label: titles || "Options", glyph: "bi-sliders", count: count(widgets), draw: () => [...extras, ...viewNodes(widgets)]}] : [];
    const own = parts.flatMap((part) => (part.cats ? part.cats() : [])).map((cat) => ({...cat, id: `${HERE}${cat.id}`}));
    return {everywhere: entry.spec.general(), here: [...view, ...own], extras};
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

  function findIn(pane, text) {
    const words = text.trim().toLowerCase();
    for (const row of pane.querySelectorAll("[data-find]")) {
      row.hidden = Boolean(words) && !row.getAttribute("data-find").includes(words);
    }
  }

  function tabOf(entry, widgets, cat, picked) {
    const tip = cat.bare && cat.off ? `${cat.label}: ${cat.off}` : cat.off || cat.label;
    const tab = el("button", {type: "button", role: "tab", class: "funnel-cat", "data-cat": cat.id, "data-off": Boolean(cat.off), "aria-selected": String(cat === picked), "data-tip": tip, "aria-label": cat.bare ? tip : null},
      glyph(cat.glyph), cat.bare ? null : el("span", {class: "funnel-word"}, cat.label), cat.count ? el("span", {class: "funnel-item-count"}, String(cat.count)) : null);
    tab.addEventListener("click", () => {
      entry.cat = cat.id;
      fillPanes(entry, widgets);
    });
    return tab;
  }

  function groupOf(entry, widgets, picked, [id, title, cats, none]) {
    return el("div", {class: "funnel-cat-group", role: "group", "data-group": id, "aria-label": title},
      el("p", {class: "funnel-cats-title"}, title), cats.length ? cats.map((cat) => tabOf(entry, widgets, cat, picked)) : el("p", {class: "muted funnel-cats-none"}, none));
  }

  /**
   * Draws the two-pane panel of the one filter: on the left the Everywhere group, then "This page: <name>" only while
   * the page drawn now gives entries; on the right the picked category's options; a pick changes only the right pane.
   * A category with search carries a search field, kept across redraws. While the page gives view options it draws
   * shut too, and keeps the page's options pane drawn but idle under another pick: pressKey() and the view code find
   * the view's controls in the page.
   */
  function fillPanes(entry, widgets) {
    const groups = categoriesOf(entry, widgets);
    const cats = [...groups.everywhere, ...groups.here];
    const name = sectionName();
    const fresh = groups.extras.length !== entry.extras.length || groups.extras.some((node, index) => node !== entry.extras[index]);
    const sig = JSON.stringify([signature(widgets), entry.spec.sig(), partsHere().map((part) => (part.sig ? part.sig() : "")), name, entry.cat, cats.map((cat) => [cat.id, cat.count, cat.off || ""])]);
    if (!fresh && entry.sig === sig) {
      return;
    }
    entry.sig = sig;
    entry.extras = groups.extras;
    const picked = cats.find((cat) => cat.id === entry.cat) || cats[0];
    entry.cat = picked ? picked.id : "";
    const again = focusKey(entry.box);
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
    const head = el("div", {class: "funnel-head"}, el("strong", {}, entry.label), el("span", {class: "spacer"}), resetButton(entry, widgets), close);
    const tabs = el("div", {class: "funnel-cats", role: "tablist", "aria-orientation": "vertical", "aria-label": "Filter categories"},
      groupOf(entry, widgets, picked, ["everywhere", "Everywhere", groups.everywhere, "Nothing to filter."]),
      groups.here.length ? groupOf(entry, widgets, picked, ["page", `This page: ${name}`, groups.here, ""]) : null);
    const typing = document.activeElement && document.activeElement.hasAttribute && document.activeElement.hasAttribute("data-find-field") && entry.box.contains(document.activeElement);
    entry.box.replaceChildren(head, tabs, pane, ...(idle ? [idle] : []));
    if (typing) {
      const field = pane.querySelector("[data-find-field]");
      field.focus({preventScroll: true});
      field.setSelectionRange(field.value.length, field.value.length);
    } else {
      refocus(entry.box, again);
    }
  }

  /**
   * @param entry - the one filter.
   * @param widgets - the page's widget keys with a section.
   * Sets every filter back: the Everywhere ones through spec.reset(), each page entry's through its reset(), the
   * page's sections through showAll().
   */
  function clearAll(entry, widgets) {
    entry.spec.reset();
    partsHere().filter((part) => part.reset).forEach((part) => part.reset());
    showAll(widgets);
  }

  function resetButton(entry, widgets) {
    const reset = el("button", {type: "button", class: "btn small soft funnel-reset", title: entry.spec.clearHint || "Clear: every filter back to its default, everywhere and on this page"}, glyph("bi-x-circle"), "Clear");
    reset.disabled = !activeNow();
    reset.addEventListener("click", () => clearAll(entry, widgets));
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
    const widgets = widgetsHere();
    const total = activeNow();
    const waits = warned(widgets);
    setText(entry.count, total ? String(total) : "");
    if (entry.count.hidden !== !total) {
      entry.count.hidden = !total;
    }
    setAttr(entry.root, "data-active", String(total));
    setAttr(entry.root, "data-warn", String(waits));
    const filters = total ? `${total} ${total === 1 ? "filter" : "filters"} active` : "";
    const hidden = waits ? `${waits} waiting ${waits === 1 ? "card" : "cards"} hidden by your filter` : "";
    setAttr(entry.summary, "title", `${entry.label}: ${[hidden, filters, `everywhere and on this page: ${sectionName()}`].filter(Boolean).join("; ")}`);
    if (entry.root.open || partsHere().some((part) => part.extra && part.extra())) {
      fillPanes(entry, widgets);
    } else {
      entry.sig = "";
    }
  }

  /**
   * Repaints the one filter while it is in the page: its badge, its tooltip and, while open or while the page gives
   * view options that must stay in the page, its panel.
   */
  function paint() {
    const entry = shellOf.entry;
    if (entry && entry.root.isConnected) {
      paintOne(entry);
    }
  }

  /**
   * @param spec - the one filter of the bottom bar (decision 14):
   *   section - () => {id, name}: the page drawn now; page() entries of that id fill "This page: <name>";
   *   widgets - () => the widget keys of the page's panels and tiles, whose sections list there too;
   *   general - () => [{id, label, glyph, count, search, draw, off, bare}], the Everywhere categories; draw() gives
   *     the right pane's nodes, search adds a search field over its [data-find] rows, off an optional reason the category
   *     does not apply now: its tab greys out with the reason as its tooltip (data-tip, else the label); bare true
   *     shows the glyph and count only, with "label: reason" (or the label alone) as tooltip and accessible name;
   *   sig - () => a string that changes whenever an Everywhere category would draw differently;
   *   active - () => how many Everywhere filters are set;
   *   reset - () => void, clears the Everywhere filters behind Clear;
   *   clearHint - optional tooltip of that Clear button.
   * @param label - its accessible name, such as "Filter".
   * @returns a details.menu whose summary shows the funnel with the count of every active filter as its badge and
   * whose box holds the two-pane panel; a second call replaces the first.
   */
  function shell(spec, label) {
    const badge = el("span", {class: "funnel-count", "aria-hidden": "true"});
    const summary = el("summary", {class: "btn small ghost funnel-btn", "aria-label": label, title: label}, glyph("bi-funnel"), badge);
    const box = el("div", {class: "menu-box end funnel-box funnel-panes", role: "group", "aria-label": label});
    const root = el("details", {class: "menu funnel funnel-panel funnel-shell", "data-funnel": "page"}, summary, box);
    const entry = {root, summary, count: badge, box, spec, label, cat: "", finds: {}, sig: "", extras: []};
    root.addEventListener("toggle", () => {
      paint();
      sideOf(entry);
    });
    root.addEventListener("pointerdown", (event) => event.stopPropagation());
    shellOf.entry = entry;
    return root;
  }

  /**
   * @param widgets - () => the widget keys a page part filters.
   * @param label - its name, kept as the anchor's label.
   * @param key - tells apart the page parts, such as the widget key of a view.
   * @param panes - optional {general, extra, sig, active, reset}: general gives the part's own categories, the others
   *   as page() takes them.
   * @returns a hidden anchor instead of a funnel of its own (decision 14): while it stays in the page, the widgets and
   * panes list under "This page" of the one filter.
   */
  function button(widgets, label, key, panes = null) {
    const anchor = el("span", {class: "funnel-anchor", "data-funnel-anchor": key, "aria-label": label, hidden: true});
    const own = panes || {};
    anchors.set(key, {anchor, entries: {widgets, cats: own.general, extra: own.extra, active: own.active, reset: own.reset, sig: own.sig}});
    return anchor;
  }

  /**
   * @param cat - the category the panel opens on; the page's options, else the first category, unless given.
   * @returns whether the one filter is in the page; it opens and takes the focus.
   */
  function open(cat = "") {
    const entry = shellOf.entry;
    if (!entry || !entry.root.isConnected) {
      return false;
    }
    entry.cat = cat || VIEW_CAT;
    entry.sig = "";
    entry.root.open = true;
    paintOne(entry);
    sideOf(entry);
    entry.summary.focus({preventScroll: true});
    return true;
  }

  /**
   * @param entry - the open filter: its box hangs from the button's right edge, and from its left edge instead when
   * that would cut it off at the left of the window.
   */
  function sideOf(entry) {
    delete entry.box.dataset.side;
    if (entry.root.open && entry.box.getBoundingClientRect().left < 0) {
      entry.box.dataset.side = "start";
    }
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

  return {PATH, KINDS, VIEW_CAT, HERE, section, page, flipped, flip, count, warned, showAll, has, items: itemsOf, active: activeNow, shell, button, open, paint, hideColumns, boot};
})();
if (typeof module === "object" && module.exports) {
  module.exports = Funnel;
}
