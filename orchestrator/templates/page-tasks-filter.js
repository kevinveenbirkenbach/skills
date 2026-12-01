  const QUERY_PICKS = TASK_FILTERS.map(([id]) => id).filter((id) => id !== "all" && id !== "operator");
  const BOOKMARK_NAME = 120;
  const SHARED_FILTER = "filter.query";
  const KIND_WORDS = {task: "Task", ...Object.fromEntries(Object.entries(TASK_KINDS).map(([id, [word]]) => [id, word]))};

  const taskQueryContext = () => ({me: HUMAN, stale: (row) => Plan.stale(row, state.now), running: (row) => taskWorking(row, Kanban.marks(row, markSources()))});

  /**
   * @param {string} text the search field.
   * @returns {string} the Status radio the field ticks: its one status:open, work, grant or ended value, else "all".
   */
  function statusPick(text) {
    const values = TaskQuery.valuesOf(text, "status").map((value) => value.toLowerCase());
    return values.length === 1 && QUERY_PICKS.includes(values[0]) ? values[0] : "all";
  }

  /**
   * @param {string} text the query to take, from the field, a menu, a bookmark or the ?q= of the hash.
   * Sets taskView.q and the Status radio it ticks, without drawing.
   */
  function adoptTaskQuery(text) {
    taskView.q = text;
    taskView.filter = statusPick(text);
    shareTaskQuery();
    if (taskView.dom && taskView.dom.search && taskView.dom.search.value !== text) {
      taskView.dom.search.value = text;
    }
  }

  function mirrorTaskQuery() {
    if (ui.screen !== "tasks") {
      return;
    }
    const next = TaskQuery.hashWith(window.location.hash, taskView.q);
    if (next !== window.location.hash) {
      window.history.replaceState(null, "", next);
    }
  }

  /**
   * Stores taskView.q as the one shared filter of every task view (156), server-synced for every browser.
   */
  function shareTaskQuery() {
    if (ViewStore.get(SHARED_FILTER) !== taskView.q) {
      ViewStore.set(SHARED_FILTER, taskView.q);
    }
  }

  function redrawFiltered() {
    drawTasks();
    if (ui.screen === "match") {
      drawMatch(true);
    }
    Funnel.paint();
  }

  /**
   * Takes the shared filter at boot: a ?q= in the hash wins and is stored, else the stored one applies; later changes
   * of another view or browser redraw the page.
   */
  function sharedFilterBoot() {
    const hashed = TaskQuery.queryOf(window.location.hash);
    adoptTaskQuery(hashed || ViewStore.get(SHARED_FILTER));
    ViewStore.on(SHARED_FILTER, (text) => {
      if (typeof text === "string" && text !== taskView.q) {
        adoptTaskQuery(text);
        mirrorTaskQuery();
        redrawFiltered();
      }
    });
  }

  function setTaskQuery(text) {
    adoptTaskQuery(text);
    mirrorTaskQuery();
    redrawFiltered();
  }

  /**
   * @returns {HTMLElement[]} one chip per top-level token of a filter query, a malformed one marked with its reason,
   * each with an x that takes the token out of the field; [] for a plain text search.
   */
  function queryChips() {
    const text = taskView.q;
    if (TaskQuery.parse(text).plain) {
      return [];
    }
    return TaskQuery.topLevel(text).map((item) => {
      const error = item.kind === "close" ? "no ( opens this )" : item.error;
      const words = revealed(item.raw);
      return h("span", {class: "chip query-chip", "data-kind": item.kind, "data-error": error ? "true" : "false", role: "group", "aria-label": error ? `${words}: ${error}` : words, title: error ? `${words}: ${error}` : words},
        h("span", {class: "query-chip-word"}, words),
        h("button", {type: "button", class: "x", ...named(`Remove ${words}`, `Remove ${words} from the filter`), on: {click: () => setTaskQuery(TaskQuery.without(text, item.start, item.end))}}, icon("bi-x-lg")));
    });
  }

  /**
   * @param {string} key the query key the category writes.
   * @param {string} label the category's name.
   * @param {string} name the category's icon.
   * @param {Object[]} entries each {value, label, count, face}: one checkbox, face true for an agent avatar that opens
   * the agent (053).
   * @param {boolean} search whether the pane carries a search field over its entries.
   * @returns {Object} a category of the filter panel (156): its right pane holds All / None, then one checkbox per
   * entry with its count; every tick writes key:values into the shared filter, the ticks read it back, and a value
   * typed but not listed stays.
   */
  function filterCat(key, label, name, entries, search = false) {
    const ticked = TaskQuery.valuesOf(taskView.q, key);
    const lowered = new Set(ticked.map((value) => value.toLowerCase()));
    const draw = () => {
      const listed = new Set(entries.map((entry) => entry.value.toLowerCase()));
      const extra = ticked.filter((value) => !listed.has(value.toLowerCase()));
      const write = (values) => setTaskQuery(TaskQuery.withValues(taskView.q, key, [...extra, ...values]));
      const boxes = entries.map((entry) => h("input", {type: "checkbox", value: entry.value, "data-pick": `${key}:${entry.value}`, checked: lowered.has(entry.value.toLowerCase()), on: {change: () => write(boxes.filter((box) => box.checked).map((box) => box.value))}}));
      const shown = boxes.filter((box) => box.checked).length;
      const all = h("input", {type: "checkbox", "data-pick": `${key}:*`, checked: entries.length > 0 && shown === entries.length, on: {change: (event) => write(event.target.checked ? entries.map((entry) => entry.value) : [])}});
      all.indeterminate = shown > 0 && shown < entries.length;
      const rows = entries.map((entry, index) => h("label", {class: "check task-sub-pick", "data-find": `${entry.label} ${entry.value}`.toLowerCase(), title: revealed(`${entry.label}: ${entry.count}`)},
        boxes[index], entry.face ? agentFace(entry.value, false) : null, h("span", {class: "task-filter-word"}, revealed(entry.label)), counter(entry.count)));
      return [h("div", {class: "task-sub-box", "data-sub": key, role: "group", "aria-label": label},
        entries.length ? h("label", {class: "check task-sub-pick task-sub-all", title: `All or none of ${label}`}, all, h("span", {class: "task-filter-word"}, "All / None")) : h("p", {class: "muted"}, `No ${label.toLowerCase()} in the register.`),
        rows)];
    };
    return {id: key, label, glyph: name, count: entries.filter((entry) => lowered.has(entry.value.toLowerCase())).length, search, draw};
  }

  const countBy = (rows, of) => rows.reduce((found, row) => {
    const value = of(row);
    return value ? found.set(value, (found.get(value) || 0) + 1) : found;
  }, new Map());

  function agentCat(rows) {
    const context = taskQueryContext();
    const mine = rows.filter((row) => TaskQuery.matches(TaskQuery.parse("agent:me"), row, context)).length;
    const agents = TaskQuery.agentCounts(rows, agentNames()).map((entry) => ({value: entry.name, label: people()[entry.name] ? nameOf(entry.name) : entry.name, count: entry.count, face: true}));
    return filterCat("agent", "Agents", "bi-people", [{value: "me", label: "Only mine", count: mine, face: false}, ...agents], true);
  }

  function kindCat(rows) {
    const kinds = [...countBy(rows, (row) => row.kind)].sort(([a], [b]) => a.localeCompare(b, "en"));
    return filterCat("kind", "Kind", "bi-tags", kinds.map(([kind, count]) => ({value: kind, label: Object.hasOwn(KIND_WORDS, kind) ? KIND_WORDS[kind] : kind, count, face: false})));
  }

  /**
   * @param {Object[]} rows every agent task of the register.
   * @param {Object[]} more the entries of the other sources (146), {value, label, count, face}; none by default.
   * @returns {Object} the Source category (124): Agents, GitHub PRs and GitHub issues as from: values with their
   * counts, then more; nothing ticked shows every source.
   */
  function sourceCat(rows, more = []) {
    const github = GitHubInbox.rowsOf(githubView.data);
    const counts = {agents: rows.length, prs: github.filter((row) => row.kind === "pr").length, issues: github.filter((row) => row.kind === "issue").length};
    return filterCat("from", "Source", "bi-diagram-2", [...GitHubInbox.SOURCES.map(([value, label]) => ({value, label, count: counts[value], face: false})), ...more]);
  }

  function repoCat(rows) {
    const repos = [...countBy(rows, (row) => row.repo)].sort(([a], [b]) => a.localeCompare(b, "en"));
    return filterCat("repo", "Repository", "bi-git", repos.map(([repo, count]) => ({value: repo, label: repo, count, face: false})), true);
  }

  /**
   * @returns {Object} the Bookmarks category: each saved query of the hub settings applies with one click, and
   * renames or deletes behind its own buttons; ★ beside the field saves one.
   */
  function bookmarkCat() {
    const list = settings.bookmarks || [];
    const draw = () => [h("div", {class: "task-sub-box", "data-sub": "bookmarks", role: "group", "aria-label": "Bookmarks"},
      list.length ? list.map((entry) => h("div", {class: "task-bookmark", "data-bookmark": entry.name},
        h("button", {type: "button", class: "btn small ghost task-bookmark-apply", "aria-pressed": String(entry.q === taskView.q.trim()), ...named(revealed(entry.name), revealed(`Apply ${entry.name}: ${entry.q}`)), on: {click: () => setTaskQuery(entry.q)}}, h("span", {class: "task-filter-word"}, revealed(entry.name))),
        iconBtn("bi-pencil", `Rename ${revealed(entry.name)}`, "btn small ghost", () => renameBookmark(entry.name), "Rename the bookmark, signed with the passkey"),
        iconBtn("bi-trash", `Delete ${revealed(entry.name)}`, "btn small ghost", () => dropBookmark(entry.name), "Delete the bookmark, signed with the passkey")))
        : h("p", {class: "muted"}, "No bookmark yet: ★ beside the search field of Tasks saves the filter."))];
    return {id: "bookmarks", label: "Bookmarks", glyph: "bi-bookmark-star", count: list.filter((entry) => entry.q === taskView.q.trim()).length, draw};
  }

  /**
   * @param {boolean} inbox whether the panel belongs to Waits on Operator.
   * @returns {Object} the Status category: the status tabs as one radio group with their counts.
   */
  function statusCat(inbox) {
    const draw = () => [h("div", {class: "task-filters", role: "radiogroup", "aria-label": "Task filters"}, taskChips(state.tasks, inbox))];
    return {id: "status", label: "Status", glyph: "bi-funnel", count: !inbox && taskView.filter !== "all" ? 1 : 0, draw};
  }

  /**
   * @param {boolean} inbox whether the panel belongs to Waits on Operator, which keeps only Status.
   * @returns {Object[]} the general categories of the filter panel in the order of requirement 156.
   */
  function generalCats(inbox) {
    if (inbox) {
      return [statusCat(true)];
    }
    const rows = state.tasks;
    return [statusCat(false), sourceCat(rows, sourceEntries()), agentCat(rows), kindCat(rows), repoCat(rows), ...opFilterCats(), bookmarkCat()];
  }

  const sharedActive = () => TaskQuery.topLevel(taskView.q).length;

  /**
   * @param {boolean} inbox whether the panel belongs to Waits on Operator.
   * @param {function} extra () => the "This view" node of the view (board ticks, sort, range), or null.
   * @returns {Object} the panes of Funnel.button() for a task view's filter panel.
   */
  function filterPanes(inbox, extra) {
    return {general: () => generalCats(inbox), extra, active: () => (inbox ? 0 : sharedActive()), reset: inbox ? null : () => setTaskQuery(""),
      sig: () => JSON.stringify([taskView.q, ui.screen, state.tasks, settings.bookmarks, githubView.at, opView.at, waitingCount()])};
  }

  /**
   * @param {string} widget the view's widget key, whose funnel sections fill "This view".
   * @param {boolean} inbox whether the panel belongs to Waits on Operator.
   * @param {function} extra () => the view's own options node, or null.
   * @returns {HTMLElement} the one filter button of a task view's bar (156), keyed Shift+F.
   */
  function filterButton(widget, inbox, extra) {
    const node = Funnel.button(() => [widget], "Filter", widget, filterPanes(inbox, extra));
    if (!inbox) {
      node.querySelector("summary").setAttribute("data-shortcut", keyAttrs("task-filter", {})["data-shortcut"]);
    }
    node.id = "task-filter";
    return node;
  }

  function drawFilterBar(dom) {
    fadeSwap(dom.query, queryChips());
    dom.marker.setAttribute("aria-pressed", String((settings.bookmarks || []).some((entry) => entry.q === taskView.q.trim())));
    Funnel.paint();
  }

  async function storeBookmarks(list, words) {
    if (await saveSettings({...settings, bookmarks: list})) {
      toast(words, [], true);
      taskView.sig = "";
      drawTasks();
    }
  }

  const bookmarkName = (asked) => (asked || "").trim().slice(0, BOOKMARK_NAME);

  function saveBookmark() {
    const text = taskView.q.trim();
    if (!text) {
      toast("Nothing to bookmark", ["Type a filter first, such as agent:Main status:open."], false);
      return;
    }
    const found = (settings.bookmarks || []).find((entry) => entry.q === text);
    const name = bookmarkName(window.prompt("Bookmark name", found ? found.name : text));
    if (name) {
      storeBookmarks(TaskQuery.saved(settings.bookmarks || [], name, text), `Bookmark saved: ${revealed(name)}`);
    }
  }

  function renameBookmark(from) {
    const to = bookmarkName(window.prompt("New bookmark name", from));
    if (!to || to === from) {
      return;
    }
    const next = TaskQuery.renamed(settings.bookmarks || [], from, to);
    if (!next) {
      toast("Name taken", [`Another bookmark is called ${revealed(to)}.`], false);
      return;
    }
    storeBookmarks(next, `Bookmark renamed: ${revealed(to)}`);
  }

  function dropBookmark(name) {
    storeBookmarks(TaskQuery.dropped(settings.bookmarks || [], name), `Bookmark deleted: ${revealed(name)}`);
  }
