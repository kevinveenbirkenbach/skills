  const LEGEND_PARTS = ".legend, .res-legend, .home-metric > .legend-chips";
  const LEGEND_PATHS = {view: "legend.views", tile: "legend.tiles"};
  const FUNNEL_SLOTS = "[data-funnel-slot], [data-legend-slot]";
  const FUNNEL_CHIPS = ".legend-chip[data-chip][data-path]";
  const GITHUB_FUNNEL = "github";
  const GITHUB_WIDGETS = ["tasks/match", "panel:tasks/match", "tasks/list", "tasks/board", "stream"];
  const funnelView = {buttons: new WeakMap(), legends: new Map()};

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
   * @param name - its title for the top bar funnel.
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
   * @param owner - a panel of a view or a Home tile.
   * @param widget - its widget key.
   * @param name - its title, for the button's name.
   * @param place - (button) => void putting the funnel button in its spot.
   * Gives the owner one funnel button while its widget has a funnel section, and takes it away otherwise; the Match
   * page gets the filter panel of every task view (156) instead.
   */
  function funnelFor(owner, widget, name, place) {
    const panel = widget === MATCH_PAGE;
    const made = funnelView.buttons.get(owner);
    if (made && ((!panel && !Funnel.has(widget)) || made.getAttribute("data-funnel") !== widget)) {
      vanish(made);
      funnelView.buttons.delete(owner);
    }
    if (!panel && !Funnel.has(widget)) {
      return;
    }
    const button = funnelView.buttons.get(owner) || (panel ? filterButton(widget, false, () => null) : Funnel.button(() => [widget], `Filter ${name}`, widget));
    funnelView.buttons.set(owner, button);
    place(button);
  }

  /**
   * @param host - a panel of a view.
   * @returns the spot for its funnel button: its own data-funnel-slot or data-legend-slot, else its legend row, made
   * for a panel holding a legend; null for any other panel, whose sections the top bar funnel lists.
   */
  function funnelSlot(host) {
    const own = ownOf(host, FUNNEL_SLOTS) || [...host.children].find((child) => child.classList.contains("legend-row"));
    if (own || !ownOf(host, LEGEND_PARTS)) {
      return own || null;
    }
    const row = h("div", {class: "legend-row"});
    host.prepend(row);
    return row;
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

  function markFunnels() {
    for (const host of document.querySelectorAll("#main [data-panel]")) {
      if (host.closest(".home-tile")) {
        continue;
      }
      const widget = host.dataset.panel;
      const name = host.getAttribute("aria-label") || widget;
      legendSection(host, widget, name, ownOf(host, LEGEND_PARTS) ? {path: LEGEND_PATHS.view, key: widget} : null, () => ownAll(host, FUNNEL_CHIPS));
      const slot = host.classList.contains("tasks-body") ? null : funnelSlot(host);
      if (slot) {
        funnelFor(host, widget, name, (button) => slot.lastElementChild !== button && slot.append(button));
      }
    }
    for (const tile of document.querySelectorAll(".home-tile[data-pin]")) {
      const widget = tile.dataset.pin;
      const name = tile.querySelector(".home-title").textContent || widget;
      legendSection(tile, widget, name, tile.querySelector(`.home-body :is(${LEGEND_PARTS})`) ? {path: LEGEND_PATHS.tile, key: widget} : null, () => [...tile.querySelectorAll(`.home-body ${FUNNEL_CHIPS}`)]);
      const open = tile.querySelector(".home-open");
      funnelFor(tile, widget, name, (button) => open.previousElementSibling !== button && open.before(button));
    }
    Funnel.paint();
  }

  /**
   * @returns the widget keys of the current page for the top bar funnel: every panel of a view and every funnel
   * button in it; the funnel button drops those without a section.
   */
  function pageWidgets() {
    const panels = [...document.querySelectorAll("#main [data-panel]")].filter((host) => !host.closest(".home-tile")).map((host) => host.dataset.panel);
    const buttons = [...document.querySelectorAll("#main details.funnel[data-funnel]")].map((node) => node.getAttribute("data-funnel"));
    return [...new Set([...panels, ...buttons])];
  }

  function funnelBoot() {
    sharedFilterBoot();
    Funnel.boot();
    ViewStore.on(Funnel.PATH, githubApply);
    githubApply();
    document.getElementById("funnel-top").append(Funnel.button(pageWidgets, "Filter this page", "page"));
    new MutationObserver(markFunnels).observe(document.body, {childList: true, subtree: true});
    ViewStore.on("legend", () => {
      markFunnels();
      drawHome();
      drawResources();
    });
    markFunnels();
  }
