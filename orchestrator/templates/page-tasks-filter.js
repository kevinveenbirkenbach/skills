  const BOOKMARK_NAME = 120;
  const SHARED_FILTER = "filter.query";
  const TASK_QUERY = {views: () => Nav.TASK_VIEWS.map(([view]) => `tasks/${view}`).filter((section) => section !== "tasks/queue"), keys: null};
  const QUEUE_QUERY = {views: () => ["tasks/queue"], keys: ["status", "kind"]};
  const KIND_WORDS = {task: "Task", ...Object.fromEntries(Object.entries(TASK_KINDS).map(([id, [word]]) => [id, word]))};

  /**
   * @returns {Set<string>} the queue/<id> tasks of the waiting queue jobs QueueTab.held() names held (362).
   */
  const heldTasks = () => new Set((state.queue_jobs || []).filter((job) => QueueTab.held(job)).map((job) => TaskQuery.jobRow(job).task));

  function taskQueryContext() {
    const waiting = waitsPlan();
    const held = heldTasks();
    return {me: HUMAN, stale: (row) => Plan.stale(row, state.now), running: (row) => taskWorking(row, Kanban.marks(row, markSources())), waits: (row) => Waits.holds(waiting, row), held: (row) => held.has(row.task),
      subagents: lifeChoice().subagents};
  }

  /**
   * @param {string} text the query to take, from the field, a menu, a bookmark or the ?q= of the hash.
   * Sets taskView.q, whose status: values tick the Status boxes, without drawing.
   */
  function adoptTaskQuery(text) {
    taskView.q = text;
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
    drawMatch(true, true);
    drawHome();
    drawQueue();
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
   * @param {Object[]} entries each {value, label, count, face, hue, group}: one checkbox, face true for an agent avatar
   * that opens the agent (053), hue the swatch of its card tint (266) or null for none, group an optional title it is
   * listed under, in the order the groups first appear.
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
        boxes[index], entry.face ? agentFace(entry.value, false) : null, Number.isFinite(entry.hue) ? tintSwatch(entry.hue) : null, h("span", {class: "task-filter-word"}, revealed(entry.label)), counter(entry.count)));
      const groups = [...new Set(entries.map((entry) => entry.group || ""))];
      const grouped = groups.some(Boolean) ? groups.map((group) => h("div", {class: "task-sub-group", role: "group", "data-group": group, "aria-label": group || label},
        group ? h("span", {class: "funnel-group-title"}, group) : null, rows.filter((_, index) => (entries[index].group || "") === group))) : rows;
      return [h("div", {class: "task-sub-box", "data-sub": key, role: "group", "aria-label": label},
        entries.length ? h("label", {class: "check task-sub-pick task-sub-all", title: `All or none of ${label}`}, all, h("span", {class: "task-filter-word"}, "All / None")) : h("p", {class: "muted"}, `No ${label.toLowerCase()} in the register.`),
        grouped)];
    };
    return {id: key, label, glyph: name, count: entries.filter((entry) => lowered.has(entry.value.toLowerCase())).length, search, draw};
  }

  const countBy = (rows, of) => rows.reduce((found, row) => {
    const value = of(row);
    return value ? found.set(value, (found.get(value) || 0) + 1) : found;
  }, new Map());

  /**
   * @param {Object[]} rows every agent task of the register.
   * @returns {Object} the Agents category: every live agent and every agent a waiting card belongs to, also one the
   * register does not know, so a filter can always name the owner of a card it shows or hides; an agent the lifetime
   * hides is left out and a folded subagent's count goes to its parent (262), under the Active within row; with the
   * Subagents switch on every subagent worker is its own entry counting its own rows.
   */
  function agentCat(rows) {
    const context = taskQueryContext();
    const mine = rows.filter((row) => TaskQuery.matches(TaskQuery.parse("agent:me"), row, context)).length;
    const waiting = (state.inbox || []).map((item) => item.agent).filter(Boolean).map((name) => nameOf(agentKey(name)));
    const life = agentLife();
    const counted = TaskQuery.agentCounts(rows, [...agentNames(), ...waiting], context.subagents);
    const folded = AgentLife.fold(life, counted.filter((entry) => life.parents.has(life.keys.get(entry.name))).map((entry) => [entry.name, entry.count]));
    const agents = AgentOrder.sort(counted, (entry) => agentRank(entry.name)).filter((entry) => agentShown(entry.name)).map((entry) => ({value: entry.name, label: people()[entry.name] ? nameOf(entry.name) : entry.name, count: entry.count + (folded.get(life.keys.get(entry.name)) || 0), face: Boolean(people()[agentKey(entry.name)])}));
    const cat = filterCat("agent", "Agents", "bi-people", [{value: "me", label: "Only mine", count: mine, face: false}, ...agents], true);
    return {...cat, draw: () => [lifeRow(), ...cat.draw()]};
  }

  /**
   * @param {Object[]} rows every agent task of the register.
   * @returns {Object} the Kind category (362): every task kind of rows, then every queue job kind of the register and
   * the queue (TaskQuery.kindCounts()), each with its count under its group, Tasks or Queue jobs; never a fixed list.
   */
  function kindCat(rows) {
    const kinds = TaskQuery.kindCounts(rows, state.queue_jobs || []);
    return filterCat("kind", "Kind", "bi-tags", kinds.map((entry) => ({value: entry.value, label: entry.group === "tasks" && Object.hasOwn(KIND_WORDS, entry.value) ? KIND_WORDS[entry.value] : entry.value,
      count: entry.count, face: false, hue: CardTint.kindHue(entry.value), group: STATUS_GROUP_NAMES[entry.group]})));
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
    const entries = [...GitHubInbox.SOURCES.map(([value, label]) => ({value, label, count: counts[value], face: false})), ...more];
    return filterCat("from", "Source", "bi-diagram-2", entries.map((entry) => ({...entry, hue: CardTint.sourceHue(entry.value)})));
  }

  /**
   * @returns {Object} the Waits on you category (234): one tick writes waits:operator, which keeps the waiting operator
   * rows and the tasks they hang under; its count is the waiting rows.
   */
  function waitsCat() {
    const count = waitsPlan().items.length;
    return filterCat("waits", "Waits on you", "bi-person-raised-hand", TaskQuery.WAITS_WORDS.map((value) => ({value, label: "🙋 Waits on you", count, face: false})));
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
   * @returns {Object} the Status category (362): the Tasks and Queue jobs boxes of statusBoxes() with their counts, Waits
   * on you ticked on Waits on Operator; its count is the ticked boxes.
   */
  function statusCat() {
    const draw = () => [h("div", {class: "task-filters", role: "group", "aria-label": "Task filters"}, statusBoxes(ui.screen === "inbox"))];
    return {id: "status", label: "Status", glyph: "bi-funnel", count: TaskQuery.statusTicks(taskView.q).length, draw};
  }

  /**
   * @returns {Object[]} the Everywhere categories of the one filter (decision 14) in the order of requirement 156,
   * Expired after Agents (298, decision 1).
   */
  function generalCats() {
    const rows = state.tasks;
    return [statusCat(), waitsCat(), sourceCat(rows, sourceEntries()), agentCat(rows), expiredCat(), kindCat(rows), repoCat(rows), ...opFilterCats(), bookmarkCat()];
  }

  const sharedActive = () => TaskQuery.topLevel(taskView.q).length;

  function clearEverywhere() {
    setTaskQuery("");
    expiryReset();
  }

  /**
   * @param {function} section () => {id, name} of the page drawn now.
   * @param {function} widgets () => the widget keys of the page's panels and tiles.
   * @returns {Object} the spec of Funnel.shell() for the one filter: the shared filter, the agent lifetime and Expired
   * as Everywhere, its badge counting each set token, the silence cut while it hides an agent and Expired while on.
   */
  function filterSpec(section, widgets) {
    return {section, widgets, general: generalCats, active: () => sharedActive() + lifeActive() + expiryActive(), reset: clearEverywhere, clearHint: "Clear: every filter back to its default, everywhere and on this page",
      sig: () => JSON.stringify([taskView.q, ui.screen, state.tasks, (state.queue_jobs || []).map((job) => [job.id, job.kind, job.status, QueueTab.held(job)]), settings.bookmarks, githubView.at, opView.at, waitingCount(), Waits.open(state.inbox).length, lifeView.choice, lifeView.all, lifeView.loud, ui.preset, lifeSig(), expiryView.hide])};
  }

  /**
   * @param {string} widget the view's widget key, whose funnel sections list under "This page".
   * @param {boolean} inbox whether the view is Waits on Operator, whose status the inbox fixes.
   * @param {function} extra () => the view's own options node, or null.
   * @returns {HTMLElement} the anchor of Funnel.button(): the view's sections and options list under "This page" of
   * the one filter in the bottom bar (decision 14) instead of a filter of its own.
   */
  function filterButton(widget, inbox, extra) {
    return Funnel.button(() => [widget], inbox ? "Waits on Operator" : "Filter", widget, {extra});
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
