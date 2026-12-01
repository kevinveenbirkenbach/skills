  const QUEUE_NUMBER = /^(0|[1-9][0-9]{0,5})(\.[0-9]{1,3})?$/;
  const QUEUE_REFRESH = 20000;
  const QUEUE_SUB_KEYS = {now: (attrs) => keyAttrs("queue-now", attrs), settings: (attrs) => keyAttrs("queue-settings", attrs), learned: (attrs) => keyAttrs("queue-learned", attrs)};
  const queueTab = {data: null, busy: false, staged: {}, dom: null, at: 0, sub: QueueTab.sub(stored(QueueTab.KEY, null))};

  const queueNumber = (value) => (value === null || value === undefined ? "–" : Number(value).toFixed(1).replace(/\.0$/, ""));

  /**
   * @param {string} key a setting as `<section>.<name>`.
   * @returns {number|null} its value in the learnings queue.py printed last, null when the config holds none.
   */
  function queueSetting(key) {
    const [section, name] = key.split(".");
    const values = queueTab.data ? queueTab.data[section] : null;
    return values && Object.hasOwn(values, name) ? values[name] : null;
  }

  async function fetchQueue() {
    if (queueTab.busy) {
      return;
    }
    queueTab.busy = true;
    queueTab.at = Date.now();
    try {
      const response = await fetch("/api/queue", {cache: "no-store"});
      if (response.ok) {
        queueTab.data = (await response.json()).learned;
      }
    } catch {
      ui.offline = true;
    }
    queueTab.busy = false;
    drawQueue();
  }

  /**
   * @param {string[]} argvs the queue.py arguments of each change; one passkey assertion signs them all.
   * @param {string} label what the passkey prompt and the toast name.
   * @returns {Promise<boolean>} whether the hub handed every change to the runner.
   */
  async function signQueue(argvs, label) {
    const items = argvs.map((argv) => ({kind: "queue", argv}));
    const signed = await proofFor(items, label);
    if (signed === null) {
      return false;
    }
    const result = await sendJson("/api/queue", {items, proof: signed.proof});
    toast(result.ok ? `Queue: ${label}` : `Queue: ${label}: not applied`, result.ok ? [`${items.length} → runner`] : fail(result), result.ok);
    return result.ok;
  }

  const START_NOW = {label: "Start now", asked: "Start asked"};
  const SKIP_QUEUE = {label: "Skip queue", asked: "Skip asked"};

  /**
   * @param {Object} job a waiting row of state.queue_jobs.
   * @param {Object} words {label, asked}: the button's words before and after the override is signed, START_NOW on the
   * queue cards and SKIP_QUEUE for the same override in the queue head list of Resources.
   * @returns {HTMLElement} the button: one passkey signs `queue.py override <id>`; the job then starts past the band while the live guard allows; a canceled passkey sends nothing.
   */
  function startNow(job, words) {
    const hint = job.override ? `${job.id}: ${words.label} is signed; it starts once the live guard and the disk allow` : `${words.label}: ${job.id} skips the band, slots, reservations and rank; the live guard and the disk still hold it`;
    return h("button", {type: "button", class: "btn small primary queue-start", "data-start": job.id, disabled: job.override, ...named(`${words.label}: ${job.id}`, hint), on: {click: async (event) => {
      event.stopPropagation();
      if (await signQueue([["override", job.id]], `${words.label} ${job.id}`)) {
        await load();
      }
    }}}, icon("bi-lightning-charge"), job.override ? words.asked : words.label);
  }

  function stageSetting(key, text) {
    const current = queueSetting(key);
    if (QUEUE_NUMBER.test(text) && Number(text) !== current) {
      queueTab.staged[key] = text;
    } else {
      delete queueTab.staged[key];
    }
    drawQueue();
  }

  /**
   * @param {Object} spec a field of QueueTab.groups(): {key, label, meaning}.
   * @returns {HTMLElement} its number field with its one-line meaning, holding the staged value or the current one.
   */
  function settingField(spec) {
    const {key, label, meaning} = spec;
    const staged = Object.hasOwn(queueTab.staged, key);
    const current = queueSetting(key);
    return h("label", {class: `queue-setting${staged ? " staged" : ""}`, "data-setting": key, title: meaning}, h("span", {class: "muted"}, label),
      h("input", {class: "field", type: "text", inputmode: "decimal", "data-no-history": "numeric", value: staged ? queueTab.staged[key] : current === null ? "" : String(current), placeholder: "unset", "aria-label": `${label}: ${key}`,
        on: {change: (event) => stageSetting(key, event.target.value.trim())}}), h("span", {class: "queue-meaning"}, meaning));
  }

  function queueTable(label, head, rows) {
    return h("div", {class: "table-wrap"}, h("table", {class: "queue-table", "aria-label": label},
      h("thead", {}, h("tr", {}, head.map((cell) => h("th", {scope: "col"}, cell)))),
      h("tbody", {}, rows.length ? rows : h("tr", {}, h("td", {colspan: head.length, class: "muted"}, "nothing learned yet")))));
  }

  function kindRows() {
    return Object.entries(queueTab.data.kinds).map(([kind, stats]) => h("tr", {"data-kind": kind},
      h("th", {scope: "row"}, kind, stats.light ? pill("light", "ok") : null), h("td", {}, String(stats.runs)), h("td", {}, queueNumber(stats.ram_share)), h("td", {}, queueNumber(stats.cpu_share)),
      h("td", {}, `${stats.slot_limit} (${stats.slot_source})`)));
  }

  function signatureRows() {
    return queueTab.data.signatures.map((row) => h("tr", {"data-signature": `${row.kind}: ${row.signature}`},
      h("th", {scope: "row"}, h("code", {}, row.signature)), h("td", {}, row.kind), h("td", {}, String(row.runs)), h("td", {}, queueNumber(row.minutes)),
      h("td", {}, queueNumber(row.disk_gb)), h("td", {}, queueNumber(row.ram_share)), h("td", {}, queueNumber(row.cpu_share)), h("td", {}, dash(row.need_gb))));
  }

  function historyRows() {
    return [...queueTab.data.history].reverse().map((row) => h("tr", {"data-row": row.id},
      h("td", {}, when(row.end)), h("td", {}, row.kind), h("td", {}, h("code", {}, row.signature)), h("td", {}, queueNumber(row.minutes)),
      h("td", {}, pill(String(row.exit), row.exit === 0 ? "ok" : "bad")), h("td", {}, row.override ? pill("override", "warn") : "–")));
  }

  /**
   * @param {Object} card a card of QueueTab.cards().
   * @param {Object} job its row of state.queue_jobs.
   * @returns {HTMLElement} the job as a card: its headline (its title, 130, else its id) with the command below in
   * smaller type, kind, agent, task and ETA, the id too for a titled job, the reason in plain words with the raw one as
   * its tooltip, and Start now for a waiting job.
   */
  function queueCard(card, job) {
    const facts = [...(card.command ? [["Job", card.id]] : []), ["Kind", card.kind], ["Agent", card.agent || "–"], ["Task", card.task || "–"], ["ETA", card.eta]];
    return h("li", {class: card.status === "active" ? "queue-card is-working" : "queue-card", "data-job": card.id, "data-status": card.status},
      h("div", {class: "queue-card-head"}, h("strong", {class: "queue-headline"}, revealed(card.headline)), pill(card.status === "active" ? "running" : "waiting", card.status === "active" ? "ok" : "info")),
      card.command ? h("code", {class: "job-cmd", title: revealed(card.command)}, revealed(card.command)) : null,
      h("dl", {class: "queue-card-facts"}, facts.map(([term, value]) => [h("dt", {}, term), h("dd", {}, value)])),
      h("p", {class: "queue-reason", title: card.detail || card.reason}, card.reason),
      card.status === "waiting" ? h("div", {class: "actions"}, startNow(job, START_NOW)) : null);
  }

  function queueNow() {
    const jobs = state.queue_jobs || [];
    const cards = QueueTab.cards(jobs);
    if (!cards.length) {
      return h("p", {class: "muted queue-none"}, "Nothing waits");
    }
    return h("ul", {class: "queue-cards", "aria-label": "Running and waiting jobs in grant order"}, cards.map((card) => queueCard(card, jobs.find((job) => job.id === card.id))));
  }

  const queueUnlisted = () => h("p", {class: "muted"}, "The installed queue.py has not listed its learnings: it lacks `learned --json`, or the hub cannot read the queue config.");

  function queueGroup(group) {
    const disk = group.disk.map((row) => h("li", {"data-need": `${row.kind}: ${row.signature}`}, h("code", {}, row.signature), h("span", {class: "muted"}, `${row.kind} · needs ${queueNumber(row.need_gb)} GB`)));
    const empty = !group.fields.length && !disk.length && group.id === "slots" ? h("p", {class: "muted"}, "No kind learned yet.") : null;
    return h("section", {class: "queue-group", "data-group": group.id, "aria-label": group.label}, h("h3", {}, group.label), h("p", {class: "muted"}, group.meaning),
      group.fields.length ? h("div", {class: "queue-settings", role: "group", "aria-label": group.label}, group.fields.map(settingField)) : null,
      disk.length ? h("ul", {class: "mini queue-disk", "aria-label": "Learned disk needs"}, disk) : null, empty);
  }

  function queueSettingsView() {
    if (!queueTab.data) {
      return [queueUnlisted()];
    }
    const groups = QueueTab.groups(queueTab.data);
    const advanced = groups.filter((group) => group.advanced.length);
    return [...groups.map(queueGroup), h("details", {class: "queue-advanced", "data-fold": "advanced"}, h("summary", {}, "Advanced", h("span", {class: "muted"}, " · rarely changed")),
      advanced.map((group) => h("section", {class: "queue-group", "data-group": `${group.id}-advanced`, "aria-label": `${group.label}: advanced`}, h("h4", {}, group.label),
        h("div", {class: "queue-settings", role: "group", "aria-label": `${group.label}: advanced`}, group.advanced.map(settingField)))))];
  }

  function queueLearnedView() {
    if (!queueTab.data) {
      return [queueUnlisted()];
    }
    const lines = QueueTab.summaries(queueTab.data);
    const fold = (id, title, line, table) => h("details", {class: "queue-fold", "data-fold": id}, h("summary", {}, h("strong", {}, title), h("span", {class: "muted queue-summary"}, ` · ${line}`)), table);
    return [
      fold("kinds", "Kinds", lines.kinds, queueTable("Kinds", ["Kind", "Runs", "p90 RAM %", "Median CPU %", "Slot limit"], kindRows())),
      fold("signatures", "Signatures", lines.signatures, queueTable("Signatures", ["Signature", "Kind", "Runs", "Median min", "p90 disk GB", "p95 RAM %", "p95 CPU %", "Need GB"], signatureRows())),
      fold("history", "Last runs", lines.history, queueTable("Last runs", ["Ended", "Kind", "Signature", "Minutes", "Exit", "Override"], historyRows())),
    ];
  }

  function queueApplyBar() {
    const keys = Object.keys(queueTab.staged);
    if (!keys.length) {
      return [];
    }
    const apply = async () => {
      if (await signQueue(keys.map((key) => ["config", "set", key, queueTab.staged[key]]), `Apply ${keys.length} settings`)) {
        queueTab.staged = {};
        window.setTimeout(fetchQueue, 3000);
      }
      drawQueue();
    };
    return [h("ul", {class: "mini", "aria-label": "Staged settings"}, keys.map((key) => h("li", {"data-staged": key}, h("code", {}, `${key} = ${queueTab.staged[key]}`)))), h("span", {class: "spacer"}),
      keyBtn("controls-discard", "bi-arrow-counterclockwise", "Discard", "btn ghost", () => {
        queueTab.staged = {};
        drawQueue();
      }, "Discard: drop every staged setting"),
      h("button", {type: "button", class: "btn primary", "data-queue-apply": "", ...keyAttrs("controls-apply", named(`Apply (${keys.length})`, "Apply: one passkey signs every staged setting; the runner sets each through queue.py config set")), on: {click: apply}}, icon("bi-send-check"), `Apply (${keys.length})`)];
  }

  function queueView(sub) {
    return {now: () => [queueTab.dom.jobs], settings: queueSettingsView, learned: queueLearnedView}[sub]();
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

  function drawQueue() {
    const dom = queueTab.dom;
    if (!dom || !dom.body.isConnected) {
      return;
    }
    dom.tabs.replaceChildren(queueSubTabs());
    dom.body.setAttribute("aria-labelledby", `queue-sub-${queueTab.sub}`);
    dom.body.replaceChildren(...queueView(queueTab.sub));
    if (queueTab.sub === "now") {
      fadeSwap(dom.jobs, [queueNow()]);
    }
    const bar = queueTab.sub === "settings" ? queueApplyBar() : [];
    dom.bar.hidden = !bar.length;
    dom.bar.replaceChildren(...bar);
  }

  function drawQueueJobs() {
    const dom = queueTab.dom;
    if (dom && dom.body.isConnected) {
      if (queueTab.sub === "now") {
        fadeSwap(dom.jobs, [queueNow()]);
      }
      if (Date.now() - queueTab.at >= QUEUE_REFRESH) {
        fetchQueue();
      }
    }
  }

  function homeQueue() {
    homeFetch("queue", fetchQueue);
    return h("div", {class: "stack queue-tab"}, queueNow(), ...queueSettingsView(), ...queueLearnedView(), ...queueApplyBar());
  }

  function queuePanel() {
    queueTab.dom = {tabs: h("div", {class: "queue-tabs"}), jobs: h("div", {class: "queue-now"}), body: h("div", {class: "stack", role: "tabpanel", id: "queue-sub-panel"}), bar: h("div", {class: "apply-bar", role: "region", "aria-label": "Apply queue settings", hidden: true})};
    window.setTimeout(() => {
      drawQueue();
      fetchQueue();
    }, 0);
    return h("section", {class: "card stack queue-tab", "data-panel": "stream/queue", "aria-label": "Queue"}, queueTab.dom.tabs, queueTab.dom.body, queueTab.dom.bar);
  }
