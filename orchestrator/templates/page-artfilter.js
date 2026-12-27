  const artFilter = {value: ArtFilter.clean(stored(ArtFilter.KEY, null)), memo: null};

  /**
   * @returns {object} the context of ArtFilter: the time now, the hub's session keys per agent name from the snapshot and
   * the flow edges of /api/flows (null while none are read).
   */
  function artFilterContext() {
    const sessions = {};
    for (const node of ((state.graph && state.graph.nodes) || []).filter((one) => one.kind === "session" || one.kind === "chair")) {
      const name = nameOf(node.id);
      sessions[name] = [...(sessions[name] || []), node.id];
    }
    return {now: nowSeconds(), sessions, flows: FlowLayout.context(tree.flows)};
  }

  function artFilterCats() {
    const data = tree.data && !tree.data.error ? tree.data : null;
    const key = [data, tree.flows, tree.kind, JSON.stringify(artFilter.value), Math.floor(nowSeconds() / 60), state.graph];
    if (!artFilter.memo || artFilter.memo.key.some((part, index) => part !== key[index])) {
      artFilter.memo = {key, cats: ArtFilter.categories(data, tree.kind, artFilter.value, artFilterContext())};
    }
    return artFilter.memo.cats;
  }

  /**
   * @param {object} next the new filter; kept per browser, then the tree and the funnel redraw.
   */
  function setArtFilter(next) {
    artFilter.value = ArtFilter.clean(next);
    keep(ArtFilter.KEY, artFilter.value);
    drawArtifacts();
    Funnel.paint();
  }

  /**
   * @returns {Set<string>|null} the node ids the filter keeps, each repository, branch and worktree tested as its own
   * type; null while no pick narrows the active type.
   */
  function artFilterOnly() {
    const data = tree.data && !tree.data.error ? tree.data : null;
    const context = artFilterContext();
    return data && ArtFilter.active(artFilter.value, tree.kind, context) ? ArtFilter.passing(data, artFilter.value, context) : null;
  }

  function artFilterPick(key, option) {
    const words = revealed(option.label);
    const box = h("input", {type: "checkbox", value: option.value, "data-pick": `${key}:${option.value}`, checked: option.on, disabled: Boolean(option.off),
      on: {change: (event) => setArtFilter(ArtFilter.toggled(artFilter.value, key, option.value, event.target.checked))}});
    return h("label", {class: "check task-sub-pick", "data-find": `${option.label} ${option.value}`.toLowerCase(), "data-off": Boolean(option.off), title: option.off ? revealed(option.off) : `${words}: ${option.count}`},
      box, h("span", {class: "task-filter-word"}, words), option.off ? null : counter(option.count));
  }

  function artFilterCat(cat) {
    const draw = () => cat.groups.map((group) => h("div", {class: "task-sub-box", "data-sub": group.key, role: "group", "aria-label": group.label},
      h("span", {class: "funnel-group-title", title: group.hint}, group.label),
      group.options.length ? group.options.map((option) => artFilterPick(group.key, option)) : h("p", {class: "muted"}, `No ${group.label.toLowerCase()} in this type.`)));
    return {id: cat.id, label: cat.label, glyph: cat.glyph, count: cat.count, search: cat.search, off: cat.off, draw};
  }

  /**
   * @returns {HTMLElement} the one filter button of the Artifacts bar (217): the two-pane panel of 156 over the four
   * categories of ArtFilter, shared by every type and kept per browser.
   */
  function artFilterButton() {
    const panes = {
      general: () => artFilterCats().map(artFilterCat),
      sig: () => JSON.stringify(artFilterCats()),
      active: () => ArtFilter.active(artFilter.value, tree.kind, artFilterContext()),
      reset: () => setArtFilter({}),
      clearHint: "Clear: every artifacts filter back to all, for every type",
    };
    return Funnel.button(() => [], "Filter artifacts", "artifacts", panes);
  }
