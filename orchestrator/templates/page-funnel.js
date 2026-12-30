  const LEGEND_PARTS = ".legend, .res-legend, .home-metric > .legend-chips";
  const LEGEND_PATHS = {view: "legend.views", tile: "legend.tiles"};
  const FUNNEL_CHIPS = ".legend-chip[data-chip][data-path]";
  const GITHUB_FUNNEL = "github";
  const GITHUB_WIDGETS = ["tasks/match", "tasks/list", "tasks/board", "stream"];
  const QUEUE_WIDGET = "rules/queue";
  const TILE_SECTIONS = {"panel:stream/queue": QUEUE_WIDGET, "panel:stream/queue-clock": QUEUE_WIDGET};
  const RETIRED_PICKS = ["panel:resources-accounts"];
  const funnelView = {legends: new Map()};
  const QUERY_READS = [MATCH_QUERY, TASK_QUERY, QUEUE_QUERY, AGENT_QUERY];
  const NOT_USED_CAT = "not-used";
  const NOT_USED_HERE = "not used here";
  const notUsedPages = new Set();

  const legendShown = (path, key) => ViewStore.get(path)[key] !== false;

  function legendToggle(path, key) {
    const show = !legendShown(path, key);
    ViewStore.update(path, (flags) => {
      const next = {...flags};
      delete next[key];
      return show ? next : {...next, [key]: false};
    });
  }

  const ownOf = (host, selector) => [...host.querySelectorAll(selector)].find((node) => node.closest(Panels.HOSTS) === host) || null;
  const ownAll = (host, selector) => [...host.querySelectorAll(selector)].filter((node) => node.closest(Panels.HOSTS) === host);

  /**
   * @param owner - a panel of a view or a Home tile.
   * @param chips - the legend chips its body shows (LegendChips.render()).
   * @param legend - {path, key} of its legend.views or legend.tiles flag when it holds a legend, else null.
   * @returns its Legend section items: the Legend switch that shows or hides the legend in the widget, then one item
   * per series chip, on while the series is drawn; a chip of an overlay group (mode shown) is off by default.
   */
  function legendItems(owner, chips, legend) {
    const series = chips.filter((chip) => chip.isConnected).map((chip) => {
      const group = chip.closest(".legend-chips");
      return {id: ViewStore.id(chip.getAttribute("data-path"), chip.getAttribute("data-chip")), label: chip.textContent, group: group && group.getAttribute("data-mode") === "shown" ? "Overlays" : "Series",
        tone: chip.className.replace(/\blegend-chip\b/u, "").trim() || "k-plain", on: chip.getAttribute("aria-pressed") === "true", fallback: !group || group.getAttribute("data-mode") !== "shown", chip};
    });
    const shown = legend ? [{id: "legend", label: "Legend", switch: true, on: legendShown(legend.path, legend.key), hint: "Legend: shown in this widget or hidden to give the chart its room"}] : [];
    return [...shown, ...series];
  }

  /**
   * @param owner - a panel of a view or a Home tile.
   * @param widget - its widget key.
   * @param name - its title, shown when the page lists several widgets.
   * @param legend - {path, key} of its legend flag when it holds a legend, else null.
   * @param chips - () => the series chips of its body.
   * Registers its Legend section, or takes it out while it holds neither a legend nor chips; marks the owner
   * data-legend shown or hidden for the stylesheet.
   */
  function legendSection(owner, widget, name, legend, chips) {
    const gone = funnelView.legends.get(widget);
    if (!legend && !chips().length) {
      if (gone) {
        gone();
        funnelView.legends.delete(widget);
      }
      if (owner.dataset.legend) {
        delete owner.dataset.legend;
      }
      return;
    }
    funnelView.legends.set(widget, Funnel.section(widget, {kind: "legend", name, items: () => legendItems(owner, chips(), legend), onChange: (id) => {
      if (id === "legend") {
        legendToggle(legend.path, legend.key);
        return;
      }
      const item = legendItems(owner, chips(), legend).find((one) => one.id === id);
      if (item && item.chip) {
        item.chip.click();
      }
    }}));
    const state = !legend || legendShown(legend.path, legend.key) ? "shown" : "hidden";
    if (owner.dataset.legend !== state) {
      owner.dataset.legend = state;
    }
  }

  /**
   * @returns {Set<string>} the owner:<owner> and repo:<owner/name> ids the funnel hides in every GitHub view, kept in
   * the view store under the shared widget GITHUB_FUNNEL because GitHubInbox.hide() holds one set for the whole page.
   */
  const githubHidden = () => Funnel.flipped(GITHUB_FUNNEL, "show");

  function githubApply() {
    const ids = [...githubHidden()];
    const picked = (prefix) => ids.filter((id) => id.startsWith(prefix)).map((id) => id.slice(prefix.length));
    GitHubInbox.hide({owners: picked("owner:"), repos: picked("repo:")});
  }

  /**
   * @returns {Array<object>} the GitHub part of a Show section: per owner of the served PRs and issues one item, then
   * one per repository, each with its count and on while not hidden here. The Stream loads no GitHub data of its own,
   * so drawing the section asks for it; the menu's next paint lists the owners.
   */
  function githubItems() {
    needGithub();
    const off = githubHidden();
    return GitHubInbox.ownersOf(githubView.data).flatMap((owner) => [
      {id: `owner:${owner.owner}`, label: owner.owner, group: "GitHub owners", count: owner.count, on: !off.has(`owner:${owner.owner}`)},
      ...owner.repos.map((repo) => ({id: `repo:${repo.repo.toLowerCase()}`, label: repo.repo, group: "GitHub repositories", count: repo.count, on: !off.has(`repo:${repo.repo.toLowerCase()}`)})),
    ]);
  }

  function githubPick(id, on) {
    Funnel.flip(GITHUB_FUNNEL, "show", id, !on);
    drawStream();
    drawTasks();
  }
  GITHUB_WIDGETS.forEach((widget) => Funnel.section(widget, {kind: "show", id: "github", items: githubItems, onChange: githubPick}));

  /**
   * @returns {Object[]} the Show items of the Queue page (decision 14): one per job class, then one per agent of the
   * listed jobs, each with its count and on while its jobs show; the job kinds are the Kind of the one filter (362).
   */
  function queueFilterItems() {
    const jobs = state.queue_jobs || [];
    const listed = (field, group) => [...countBy(jobs, (job) => job[field])].sort(([a], [b]) => String(a).localeCompare(String(b), "en"))
      .map(([value, total]) => ({id: ViewStore.id(field, value), label: String(value), group, count: total}));
    return [...listed("class", "Classes"), ...listed("agent", "Agents")];
  }

  /**
   * @param {Object} job a row of state.queue_jobs.
   * @returns {boolean} whether the Queue page's filter lets it through: neither its class nor its agent is hidden.
   */
  function queueJobShown(job) {
    const off = Funnel.flipped(QUEUE_WIDGET, "show");
    return !off.has(ViewStore.id("class", job.class)) && !off.has(ViewStore.id("agent", job.agent));
  }
  Funnel.section(QUEUE_WIDGET, {kind: "show", name: "Queue", items: queueFilterItems, onChange: () => drawQueueJobs()});
  Funnel.page("match", {name: "Match", widgets: () => [MATCH_PAGE]});
  Funnel.page("tasks/queue", {name: "Queue", widgets: () => [QUEUE_WIDGET]});
  Funnel.page("data", {name: "Data", widgets: () => [DATA_WIDGET]});
  Funnel.page("stream", {key: "stream-options", name: "Stream", extra: () => (stream.dom ? stream.dom.options : null), active: streamFilterActive, reset: streamFilterReset, sig: streamFilterSig});

  /**
   * @returns {Object} {id, name} of the page drawn now for the one filter: the sub-view page shownSubView() names, as
   * screen/path named by its label, such as tasks/queue "Queue" or rules/rules/skips "GitHub skip rules"; else the
   * screen named by its tab, Stream too, whose sub-views are saved filters of its one page.
   */
  function filterSection() {
    const view = shownSubView(ui.screen);
    const above = view.split("/").slice(0, -1).join("/") || null;
    const sub = view ? Nav.subViews(ui.screen, above).find((entry) => entry.path === view && entry.view) : null;
    if (sub) {
      return {id: `${ui.screen}/${view}`, name: sub.label};
    }
    const tab = Nav.TABS.find(([id]) => id === ui.screen);
    return {id: ui.screen, name: tab ? tab[1] : ui.screen.charAt(0).toUpperCase() + ui.screen.slice(1)};
  }

  /**
   * @param {Array<string[]|null>} sets key sets, null for the whole query.
   * @returns {string[]|null} their union, null while one of them is the whole query.
   */
  const keyUnion = (sets) => (sets.includes(null) ? null : [...new Set(sets.flat())]);

  /**
   * @param {string} section a page as filterSection() names it.
   * @returns {string[]|null} the keys of the shared filter the page applies (255), as each reader of QUERY_READS
   * declares them beside its code: null for the whole query, none on a page no reader serves.
   */
  const viewKeys = (section) => keyUnion(QUERY_READS.filter((read) => read.views().includes(section)).map((read) => read.keys));

  /**
   * @param {string} hash a location hash such as #tasks/list.
   * @returns {string} the page it opens as filterSection() names it: screen/view below a sub-view, else the screen.
   */
  function sectionOfHash(hash) {
    const route = Nav.route(hash, 1);
    return route.view ? `${route.screen}/${route.view}` : route.screen;
  }

  /**
   * @param {string} widget a widget key of pageWidgets().
   * @returns {string[]|null} for the pin kind:id of a Home tile the keys of the page its origin opens, else none.
   */
  function tileKeys(widget) {
    const cut = widget.indexOf(":");
    const found = cut > 0 ? Panels.lookup(widget.slice(0, cut), widget.slice(cut + 1)) : null;
    return found ? viewKeys(sectionOfHash(found.origin)) : [];
  }

  /**
   * @param {string} section the page drawn now.
   * @param {string[]} widgets its widget keys.
   * @returns {string[]|null} the keys the page and its tiles apply, null while one of them applies the whole query.
   */
  const keysHere = (section, widgets) => keyUnion([viewKeys(section), ...widgets.map(tileKeys)]);

  /**
   * @param {string} text the shared filter.
   * @param {string[]|null} keys the keys a page applies, null for the whole query.
   * @returns {Object[]} the items of TaskQuery.topLevel() the page leaves unused: all but the tokens
   * TaskQuery.appliedOf() gives for the keys; a top-level OR too, since such a page joins those tokens with AND.
   */
  function unusedTokens(text, keys) {
    if (keys === null) {
      return [];
    }
    const used = new Set(TaskQuery.appliedOf(text, keys).map((item) => item.start));
    return TaskQuery.topLevel(text).filter((item) => !used.has(item.start));
  }

  /**
   * @param {string} section the page drawn now.
   * @returns {Object[]} the "This page" category of the shared filter's tokens the page does not apply, each a greyed
   * chip that filters nothing here (decision 2 of 255); none while the page applies every token.
   */
  function unusedCats(section) {
    const words = unusedTokens(taskView.q, keysHere(section, pageWidgets())).map((item) => revealed(item.raw));
    const draw = () => [h("div", {class: "funnel-unused", role: "list", "aria-label": NOT_USED_HERE},
      words.map((word) => h("span", {class: "chip funnel-unused-chip", role: "listitem", "data-off": true, "data-tip": `${word}: ${NOT_USED_HERE}`}, icon("bi-slash-circle"), h("span", {class: "funnel-word"}, word))))];
    return words.length ? [{id: NOT_USED_CAT, label: "Not used here", glyph: "bi-slash-circle", count: words.length, off: words.join(", "), bare: true, draw}] : [];
  }

  /**
   * @returns {Object} filterSection() of the page drawn now, the page given the category of unusedCats() once.
   */
  function filterPage() {
    const found = filterSection();
    if (!notUsedPages.has(found.id)) {
      notUsedPages.add(found.id);
      Funnel.page(found.id, {key: NOT_USED_CAT, cats: () => unusedCats(found.id)});
    }
    return found;
  }

  function markFunnels() {
    for (const host of document.querySelectorAll("#main [data-panel]")) {
      if (host.closest(".home-tile")) {
        continue;
      }
      const widget = host.dataset.panel;
      legendSection(host, widget, host.getAttribute("aria-label") || widget, ownOf(host, LEGEND_PARTS) ? {path: LEGEND_PATHS.view, key: widget} : null, () => ownAll(host, FUNNEL_CHIPS));
    }
    for (const tile of document.querySelectorAll(".home-tile[data-pin]")) {
      const widget = tile.dataset.pin;
      legendSection(tile, widget, tile.querySelector(".home-title").textContent || widget, tile.querySelector(`.home-body :is(${LEGEND_PARTS})`) ? {path: LEGEND_PATHS.tile, key: widget} : null, () => [...tile.querySelectorAll(`.home-body ${FUNNEL_CHIPS}`)]);
    }
    Funnel.paint();
  }

  /**
   * @param {string} widget a widget key.
   * @returns {boolean} whether one of its sections keeps picks in the view store: an item whose state its caller does
   * not keep itself.
   */
  const keepsPicks = (widget) => Funnel.KINDS.some(([kind]) => Funnel.items(widget, kind).some((item) => !item.own));

  /**
   * @param {string} key a widget key.
   * @returns {string} the key whose picks it shares: its section in TILE_SECTIONS, else Panels.filterKey().
   */
  const sectionOf = (key) => TILE_SECTIONS[key] || Panels.filterKey(key);

  /**
   * @returns the widget keys of the page drawn now for the one filter: every panel of a view and every Home tile, and
   * for a tile that keeps no picks of its own the section whose picks it shares (sectionOf(), 250); the filter drops
   * those without a section.
   */
  function pageWidgets() {
    const panels = [...document.querySelectorAll("#main [data-panel]")].filter((host) => !host.closest(".home-tile")).map((host) => host.dataset.panel);
    const tiles = [...document.querySelectorAll("#main .home-tile[data-pin]")].map((tile) => tile.dataset.pin);
    const shared = tiles.filter((key) => !keepsPicks(key)).map(sectionOf).filter((key) => keepsPicks(key));
    return [...new Set([...panels, ...tiles, ...shared])];
  }

  function dropTilePicks() {
    const stale = Object.keys(ViewStore.get(Funnel.PATH)).filter((widget) => RETIRED_PICKS.includes(widget));
    if (stale.length) {
      ViewStore.update(Funnel.PATH, (all) => Object.fromEntries(Object.entries(all).filter(([widget]) => !stale.includes(widget))));
    }
  }

  function funnelBoot() {
    sharedFilterBoot();
    pickBoot();
    Funnel.boot();
    ViewStore.on(Funnel.PATH, githubApply);
    ViewStore.on(Funnel.PATH, dropTilePicks);
    githubApply();
    dropTilePicks();
    const shell = Funnel.shell(filterSpec(filterPage, pageWidgets), "Filter");
    shell.id = "task-filter";
    shell.querySelector("summary").setAttribute("data-shortcut", keyAttrs("task-filter", {})["data-shortcut"]);
    document.getElementById("dock-filter").append(shell);
    Panels.watch(document.body, `[data-panel], .home-tile, ${LEGEND_PARTS}, ${FUNNEL_CHIPS}`, markFunnels);
    ViewStore.on("legend", () => {
      markFunnels();
      drawHome();
      drawResources();
    });
    markFunnels();
  }
