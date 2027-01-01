  const QUEUE_REFRESH = 20000;
  const QUEUE_SUB_KEYS = {now: (attrs) => keyAttrs("queue-now", attrs), settings: (attrs) => keyAttrs("queue-settings", attrs)};
  const queueTab = {data: null, priority: null, busy: false, staged: {}, dom: null, home: null, clockDial: null, clockTile: null, tune: null, at: 0, sub: QueueTab.sub(stored(QueueTab.KEY, null)), mode: QueueClock.mode(stored(QueueClock.KEY, null)), dial: null,
    selected: new Set(), cards: {}, pinned: {}, duration: QueueTab.DEFAULT_DURATION, open: null, page: null, asked: {}, askTimer: 0, dragged: null, draft: {agent: "", kind: "", subkind: "", mode: "flexible"}};
  const queueRow = {carousel: QueueTab.carousel(stored(QueueTab.CAROUSEL_KEY, null)), left: 0, hover: false, focus: false, timer: 0, motion: {page: null, home: null}};

  async function fetchQueue() {
    if (queueTab.busy) {
      return;
    }
    queueTab.busy = true;
    queueTab.at = Date.now();
    try {
      const response = await fetch("/api/queue", {cache: "no-store"});
      if (response.ok) {
        const body = await response.json();
        queueTab.data = body.learned;
        queueTab.priority = body.priority;
      }
    } catch {
      ui.offline = true;
    }
    queueTab.busy = false;
    drawQueue();
    drawAgentOrder();
  }

  /**
   * @param {string[]} argvs the queue.py arguments of each change; one passkey assertion signs them all.
   * @param {string} label what the passkey prompt names.
   * @returns {Promise<Object|null>} {items, proof} once the passkey signed, null for a canceled passkey.
   */
  async function proveQueue(argvs, label) {
    const items = argvs.map((argv) => ({kind: "queue", argv}));
    const signed = await proofFor(items, label, undefined, argvs.map(SignItems.items.queue));
    return signed === null ? null : {items, proof: signed.proof};
  }

  /**
   * @param {Object} signed proveQueue()'s {items, proof}.
   * @param {string} label what the toast names.
   * @returns {Promise<Object>} the hub's answer; the toast tells whether every change went to the runner.
   */
  async function sendQueue(signed, label) {
    const result = await sendJson("/api/queue", signed);
    toast(result.ok ? `Queue: ${label}` : `Queue: ${label}: not applied`, result.ok ? [`${signed.items.length} → runner`] : fail(result), result.ok);
    return result;
  }

  /**
   * @param {string[]} argvs the queue.py arguments of each change; one passkey assertion signs them all.
   * @param {string} label what the passkey prompt and the toast name.
   * @returns {Promise<boolean>} whether the hub handed every change to the runner.
   */
  async function signQueue(argvs, label) {
    const signed = await proveQueue(argvs, label);
    return signed !== null && (await sendQueue(signed, label)).ok;
  }

  function queueView(sub) {
    return {now: () => [queueTab.dom.kept, queueTab.dom.reviews, queueTab.dom.jobs, queueTab.dom.waits, queueTab.dom.more], settings: queueSettingsView}[sub]();
  }

  function pickQueueSub(id) {
    queueTab.sub = QueueTab.sub(id);
    keep(QueueTab.KEY, queueTab.sub);
    drawQueue();
  }

  function queueSubTab([id, label, glyph]) {
    const attrs = {type: "button", role: "tab", id: `queue-sub-${id}`, "data-sub": id, "aria-controls": "queue-sub-panel", "aria-selected": String(queueTab.sub === id), on: {click: () => pickQueueSub(id)}};
    return h("button", {...attrs, ...QUEUE_SUB_KEYS[id](named(label))}, icon(glyph), label);
  }

  function queueSubTabs() {
    return h("div", {class: "segmented queue-subs", role: "tablist", "aria-label": "Queue"}, QueueTab.SUBS.map(queueSubTab));
  }

  /**
   * @param {boolean} now whether the Now sub-tab shows.
   * Marks the picked sub-tab, mode and shown groups (the shared filter's Status, 362) in the tabs row queuePanel() built
   * once, so a pressed tab, mode or switch keeps its node and its focus, and shows the mode switch on Now and the Row
   * menu in Row mode only.
   */
  function drawQueueTabs(now) {
    const tabs = queueTab.dom.tabs;
    tabs.querySelectorAll("[data-sub]").forEach((tab) => tab.setAttribute("aria-selected", String(tab.dataset.sub === queueTab.sub)));
    tabs.querySelectorAll("button[data-mode]").forEach((mode) => mode.setAttribute("aria-pressed", String(mode.dataset.mode === queueTab.mode)));
    tabs.querySelectorAll("button[data-show]").forEach((show) => show.setAttribute("aria-pressed", String(queueShown(show.dataset.show))));
    tabs.querySelector(".queue-modes").hidden = !now;
    tabs.querySelector(".queue-shows").hidden = !now || queueTab.mode !== "clock";
    tabs.querySelector(".queue-menu").hidden = !now || queueTab.mode !== "row";
  }

  function drawQueue() {
    const dom = queueTab.dom;
    if (!dom || !dom.body.isConnected) {
      return;
    }
    const now = queueTab.sub === "now";
    drawQueueTabs(now);
    dom.pause.replaceChildren(pauseControl());
    placePauseMenu(dom.pause);
    dom.body.setAttribute("aria-labelledby", `queue-sub-${queueTab.sub}`);
    const nodes = queueView(queueTab.sub);
    if (dom.body.firstElementChild !== nodes[0]) {
      dom.body.replaceChildren(...nodes);
    }
    if (now) {
      dom.more.replaceChildren(runnerContainers());
      drawQueueNow();
      drawQueueWaits();
    }
    const bar = queueTab.sub === "settings" ? queueApplyBar() : [];
    dom.bar.hidden = !bar.length;
    dom.bar.replaceChildren(...bar);
  }

  function drawQueueJobs() {
    settleAsked();
    const dom = queueTab.dom;
    if (dom && dom.body.isConnected) {
      if (queueTab.sub === "now") {
        drawQueueNow();
        drawQueueWaits();
      }
      if (Date.now() - queueTab.at >= QUEUE_REFRESH) {
        fetchQueue();
      }
    }
  }

  function repaintQueue() {
    drawQueueJobs();
    if ([queueTab.home, queueTab.clockTile].some((one) => one && one.isConnected)) {
      drawHome();
    }
    if (queueTab.tune && queueTab.tune.box.isConnected) {
      queueTab.tune.fill();
    }
  }

  /**
   * @returns {HTMLElement} the Home widget of the queue (299, decision 2): the cards strip alone, no menu, heading,
   * agent feedback or settings. queueTab.home counts as shown while the strip or a pinned area of it (301) is in the page.
   */
  function homeQueue() {
    homeFetch("queue", fetchQueue);
    queueGlide();
    const strip = queueNow(true);
    const marks = [strip, ...strip.querySelectorAll("[data-area]")];
    queueTab.home = {get isConnected() {
      return marks.some((node) => node.isConnected);
    }};
    return strip;
  }

  function queuePanel() {
    queueRow.motion.page = null;
    queueTab.dial = null;
    const pause = h("span", {class: "queue-pause-slot"});
    queueTab.dom = {tabs: h("div", {class: "queue-tabs"}, queueSubTabs(), queueModes(), queueShows(), queueMenu(), pause), pause, kept: h("div", {hidden: true}), reviews: h("div", {class: "queue-reviews"}), jobs: h("div", {class: "queue-now"}), waits: h("div", {class: "stack queue-waits"}), more: h("div", {class: "stack"}),
      body: h("div", {class: "stack", role: "tabpanel", id: "queue-sub-panel"}), bar: h("div", {class: "apply-bar", role: "region", "aria-label": "Apply queue settings", hidden: true})};
    drawQueueTabs(queueTab.sub === "now");
    queueGlide();
    window.setTimeout(() => {
      drawQueue();
      fetchQueue();
    }, 0);
    return h("section", {class: "card stack queue-tab", "data-panel": "stream/queue", "aria-label": "Queue"}, queueTab.dom.tabs, queueTab.dom.body, queueTab.dom.bar);
  }

  /**
   * @returns {HTMLElement} Tasks › Queue (316): the queue page, its title in the bottom bar, as the leaf tasks/queue.
   */
  function queueScreen() {
    return h("div", {class: "graph tasks"}, PageBar.tools("tasks", boxHead("Queue", "queue-head", h("h2", {class: "box-title"}, "Queue"))),
      h("div", {class: "tasks-body"}, queuePanel()));
  }
