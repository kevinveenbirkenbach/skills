  const QUEUE_NUMBER = /^(0|[1-9][0-9]{0,5})(\.[0-9]{1,3})?$/;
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
    const origin = QueueControls.origin(queueTab.data, key);
    return h("label", {class: `queue-setting${staged ? " staged" : ""}`, "data-setting": key, title: meaning}, h("span", {class: "muted"}, label),
      h("input", {class: "field", type: "text", inputmode: "decimal", "data-no-history": "numeric", value: staged ? queueTab.staged[key] : current === null ? "" : String(current), placeholder: "unset", "aria-label": `${label}: ${key}`,
        on: {change: (event) => stageSetting(key, event.target.value.trim())}}), h("span", {class: "queue-meaning"}, meaning),
      origin ? h("small", {class: "muted queue-origin", "data-origin": key}, origin) : null);
  }

  function queueTable(label, head, rows) {
    return h("div", {class: "table-wrap"}, h("table", {class: "queue-table", "aria-label": label},
      h("thead", {}, h("tr", {}, head.map((cell) => h("th", {scope: "col"}, cell)))),
      h("tbody", {}, rows.length ? rows : h("tr", {}, h("td", {colspan: head.length, class: "muted"}, "nothing learned yet")))));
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
   * @param {Object} row a row of QueueTab.controlRows().
   * @param {string} field slots, ram or cpu.
   * @returns {HTMLElement} its cell: the effective value with its symbol, learned and override beneath it (the
   * override with its expiry), a mini trend, and a field that stages an override of the row's kind or subkind.
   */
  function controlCell(row, field) {
    const cell = row.cells[field];
    const key = `${row.kind}|${field}`;
    const points = QueueTab.trend(cell.trend, 48, 14);
    return h("td", {"data-cell": field},
      h("span", {class: "queue-effective"}, queueNumber(cell.effective), valueSymbol(cell.override)),
      h("small", {class: "muted queue-learned"}, `learned ${queueNumber(cell.learned)}`),
      cell.override ? h("small", {class: "queue-override"}, `override ${queueNumber(cell.override.value)} · ${QueueTab.expiry(cell.override.expires, nowSeconds())}`) : null,
      points ? s("svg", {class: "queue-trend", viewBox: "0 0 48 14", width: 48, height: 14, "aria-hidden": "true"}, s("polyline", {points, fill: "none", stroke: "currentColor"})) : null,
      h("input", {class: "field queue-pin", type: "text", inputmode: "decimal", "data-no-history": "numeric", value: queueTab.pinned[key] ?? "", placeholder: "override", "aria-label": `Override ${field} of ${row.kind}`,
        on: {change: (event) => {
          const text = event.target.value.trim();
          if (QUEUE_NUMBER.test(text) && (field !== "slots" || Number.isInteger(Number(text)))) {
            queueTab.pinned[key] = text;
          } else {
            delete queueTab.pinned[key];
          }
          drawQueue();
        }}}));
  }

  /**
   * @param {Object} row a row of QueueTab.controlRows().
   * @returns {HTMLElement[]} its table row and, while open, the row with its weighted run history; a click toggles it.
   */
  function controlRow(row) {
    const open = queueTab.open === row.kind;
    const toggle = () => {
      queueTab.open = open ? null : row.kind;
      drawQueue();
    };
    const history = open ? h("tr", {class: "queue-history", "data-history": row.kind}, h("td", {colspan: 5}, row.history.length ? h("ul", {class: "mini", "aria-label": `Weighted runs of ${row.kind}`},
      row.history.map((run) => h("li", {}, when(run.end), ` · RAM ${queueNumber(run.ram)} % · CPU ${queueNumber(run.cpu)} % · weight ${run.weight}`))) : h("span", {class: "muted"}, "no runs yet"))) : null;
    return [h("tr", {"data-control": row.kind, "aria-expanded": String(open)},
      h("th", {scope: "row"}, h("button", {type: "button", class: "link", ...named(row.kind, "Show its weighted run history"), on: {click: toggle}}, row.kind), h("small", {class: "muted"}, ` ${row.runs} runs`)),
      ...QueueTab.TABLE_FIELDS.map(([field]) => controlCell(row, field)), h("td", {}, row.source)), history];
  }

  function controlTable() {
    const rows = QueueTab.controlRows(queueTab.data, nowSeconds());
    return queueTable("Kinds and subkinds", ["Kind", ...QueueTab.TABLE_FIELDS.map(([, label]) => label), "Source"], rows.flatMap(controlRow));
  }

  /**
   * @returns {HTMLElement} Tasks › Queue › Controls › Overrides (270, decision 9; 316): every override in force with
   * scope, value, the learned value beneath it, expiry and author, a signed reset per row and Reset all under one
   * passkey assertion.
   */
  function overridesSection() {
    const rows = QueueTab.overrideRows(queueTab.data, nowSeconds());
    const reset = async (argv, label) => {
      if (await signQueue([argv], label)) {
        window.setTimeout(fetchQueue, 3000);
      }
    };
    return h("section", {class: "queue-group", "data-group": "overrides", "aria-label": "Overrides"}, h("h3", {}, "Overrides"),
      rows.length ? h("ul", {class: "mini queue-overrides"}, rows.map((row) => h("li", {"data-override": row.id},
        h("strong", {}, `${row.scope} · ${row.field} ${queueNumber(row.value)}`), h("small", {class: "muted"}, ` learned ${queueNumber(row.learned)} · ${row.expiry} · by ${row.by}`),
        h("button", {type: "button", class: "btn small ghost icon-only", "data-reset": row.id, ...named(`Reset ${row.id}`, "Reset: the learned value applies again at the next poll"),
          on: {click: () => reset(["overrides", "reset", row.id], `Reset override ${row.id}`)}}, icon("bi-arrow-counterclockwise"))))) : h("p", {class: "muted"}, "No override in force"),
      rows.length ? h("button", {type: "button", class: "btn small", "data-reset-all": "", ...named("Reset all", "Reset all: one passkey clears every override"),
        on: {click: () => reset(["overrides", "reset", "--all"], "Reset all overrides")}}, icon("bi-arrow-counterclockwise"), "Reset all") : null);
  }

  const queueUnlisted = () => h("p", {class: "muted"}, "The installed queue.py has not listed its learnings: it lacks `learned --json`, or the hub cannot read the queue config.");

  function queueGroup(group) {
    const disk = group.disk.map((row) => h("li", {"data-need": `${row.kind}: ${row.signature}`}, h("code", {}, row.signature), h("span", {class: "muted"}, `${row.kind} · needs ${queueNumber(row.need_gb)} GB`)));
    const empty = !group.fields.length && !disk.length && group.id === "slots" ? h("p", {class: "muted"}, "No kind learned yet.") : null;
    return h("section", {class: "queue-group", "data-group": group.id, "aria-label": group.label}, h("h3", {}, group.label), h("p", {class: "muted"}, group.meaning),
      group.fields.length ? h("div", {class: "queue-settings", role: "group", "aria-label": group.label}, group.fields.map(settingField)) : null,
      disk.length ? h("ul", {class: "mini queue-disk", "aria-label": "Learned disk needs"}, disk) : null, empty);
  }

  const FEEDBACK_OUTCOMES = [["success", "✅ Success"], ["failure", "❌ Failure"], ["cancel", "🚫 Cancel"]];
  const FEEDBACK_CHANNELS = [["call", "Call, at once"], ["post", "Post, at its turn end"], ["off", "Off, the row keeps the code"]];
  const FEEDBACK_CONTENTS = [["code", "Exit code"], ["note", "Code and note"], ["full", "Full text"]];

  /**
   * @returns {HTMLElement} the "Agent feedback" form (205): per outcome of a command row the channel and content of
   * the line its agent gets, saved into the hub settings, which mirror it to feedback.json in the council directory.
   */
  function agentFeedbackForm() {
    const select = (outcome, key, choices, label) => h("select", {class: "field", name: `feedback-${outcome}-${key}`, "aria-label": `${label} ${key}`},
      choices.map(([id, words]) => h("option", {value: id, selected: settings.feedback[outcome][key] === id}, words)));
    const rows = FEEDBACK_OUTCOMES.map(([outcome, label]) => [outcome, label, select(outcome, "channel", FEEDBACK_CHANNELS, label), select(outcome, "content", FEEDBACK_CONTENTS, label)]);
    const form = h("form", {class: "settings queue-group agent-feedback", "aria-label": "Agent feedback"}, h("h4", {}, "Agent feedback"),
      h("p", {class: "muted"}, "What the agent that added a command row hears when it ends: the channel and the content per outcome. The row always keeps its exit code; operator.py show prints the rest."),
      h("div", {class: "grid"}, rows.map(([outcome, label, channel, content]) => h("fieldset", {class: "feedback-outcome", "data-outcome": outcome}, h("legend", {}, label),
        h("label", {}, "Channel", channel), h("label", {}, "Content", content)))),
      h("div", {class: "sheet-foot"}, h("span", {class: "spacer"}), h("button", {type: "submit", class: "btn primary"}, "Save")));
    savesSettings(form, () => ({feedback: Object.fromEntries(rows.map(([outcome, , channel, content]) => [outcome, {channel: channel.value, content: content.value}]))}), "Agent feedback saved", false);
    return form;
  }

  /**
   * @returns {HTMLElement[]} the Advanced page of Controls: the rarely changed settings (times and logs among them),
   * then signatures and last runs.
   */
  function queueAdvanced() {
    const advanced = QueueTab.groups(queueTab.data).filter((group) => group.advanced.length);
    const lines = QueueTab.summaries(queueTab.data);
    const fold = (id, title, line, table) => h("details", {class: "queue-fold", "data-fold": id}, h("summary", {}, h("strong", {}, title), h("span", {class: "muted queue-summary"}, ` · ${line}`)), table);
    return [h("details", {class: "queue-advanced", "data-fold": "advanced"}, h("summary", {}, "Advanced", h("span", {class: "muted"}, " · rarely changed")),
      advanced.map((group) => h("section", {class: "queue-group", "data-group": `${group.id}-advanced`, "aria-label": `${group.label}: advanced`}, h("h4", {}, group.label),
        h("div", {class: "queue-settings", role: "group", "aria-label": `${group.label}: advanced`}, [...group.fields, ...group.advanced].filter((spec) => group.id !== "band" || group.advanced.includes(spec)).map(settingField))))),
    fold("signatures", "Signatures", lines.signatures, queueTable("Signatures", ["Signature", "Kind", "Runs", "Median min", "p90 disk GB", "p95 RAM %", "p95 CPU %", "Need GB"], signatureRows())),
    fold("history", "Last runs", lines.history, queueTable("Last runs", ["Ended", "Kind", "Signature", "Minutes", "Exit", "Override"], historyRows()))];
  }

  /**
   * @returns {HTMLElement[]} the Controls sub-tab (270, decision 6), the one queue control point of Rules › Queue (334
   * decision 3), one section group per page behind the pager's dots (decision 26110afb), each page built only while it
   * shows: Admission (the machine band, temperature cap and Jobs nachrangig of machineControls("queue") with the load
   * band), Pause and swap, Strategy with the order, Profiles (285, rings by 305) with the Priority section, the Priority ladder
   * with Why? (335), the table of kinds and subkinds with the Overrides, Agent feedback (205), then Advanced.
   */
  function queueSettingsView() {
    if (!queueTab.data) {
      return [agentFeedbackForm(), queueUnlisted(), prioritySection()];
    }
    const groups = QueueTab.groups(queueTab.data);
    const general = (...ids) => groups.filter((group) => ids.includes(group.id)).map(queueGroup);
    const kinds = () => h("section", {class: "queue-group", "data-group": "table", "aria-label": "Kinds and subkinds"}, h("h3", {}, "Kinds and subkinds"), controlTable());
    const pages = [
      ["admission", "Admission", () => [machineControls("queue"), ...general("band")]],
      ["pause", "Pause and swap", () => [...general("pause"), swapSection()]],
      ["strategy", "Strategy", () => [strategySection(), ...general("order")]],
      ["profiles", "Profiles", () => [profilesSection(), prioritySection()]],
      ["ladder", "Priority ladder", () => [ladderSection()]],
      ["kinds", "Kinds and overrides", () => [kinds(), overridesSection()]],
      ["feedback", "Agent feedback", () => [agentFeedbackForm()]],
      ["advanced", "Advanced", queueAdvanced],
    ];
    const asked = pages.findIndex(([id]) => id === queueTab.page);
    if (asked >= 0) {
      leafPages["queue-controls"] = {page: asked, size: 1, height: window.innerHeight};
      queueTab.page = null;
    }
    const {shown, pager} = pagedRows("queue-controls", pages, drawQueue, {fixed: 1, label: ([[, label]]) => label});
    return [pager, ...shown.flatMap(([, , build]) => build())].filter(Boolean);
  }

  /**
   * @returns {string[][]} the `queue.py overrides set` argv of every override staged in the Controls table, each with the
   * bar's one duration (270).
   */
  function pinnedArgvs() {
    const [, , hours] = QueueTab.DURATIONS.find(([id]) => id === queueTab.duration);
    const time = hours === null ? ["--permanent"] : ["--hours", String(hours)];
    return Object.entries(queueTab.pinned).map(([key, value]) => {
      const [scope, field] = key.split("|");
      return ["overrides", "set", scope, `--${field}`, value, ...time];
    });
  }

  function queueApplyBar() {
    const keys = Object.keys(queueTab.staged);
    const pins = Object.keys(queueTab.pinned);
    const count = keys.length + pins.length;
    if (!count) {
      return [];
    }
    const apply = async () => {
      if (await signQueue([...keys.map((key) => ["config", "set", key, queueTab.staged[key]]), ...pinnedArgvs()], `Apply ${count} changes`)) {
        queueTab.staged = {};
        queueTab.pinned = {};
        window.setTimeout(fetchQueue, 3000);
      }
      drawQueue();
    };
    const duration = pins.length ? h("select", {class: "queue-duration", "aria-label": "How long the staged overrides hold", on: {change: (event) => {
      queueTab.duration = event.target.value;
    }}}, QueueTab.DURATIONS.map(([id, label]) => h("option", {value: id, selected: id === queueTab.duration}, label))) : null;
    return [h("ul", {class: "mini", "aria-label": "Staged settings"}, keys.map((key) => h("li", {"data-staged": key}, h("code", {}, `${key} = ${queueTab.staged[key]}`))),
      pins.map((key) => h("li", {"data-pinned": key}, h("code", {}, `override ${key.replace("|", " ")} = ${queueTab.pinned[key]}`)))), h("span", {class: "spacer"}), duration,
      keyBtn("queue-discard", "bi-arrow-counterclockwise", "Discard", "btn ghost", () => {
        queueTab.staged = {};
        queueTab.pinned = {};
        drawQueue();
      }, "Discard: drop every staged setting and override"),
      h("button", {type: "button", class: "btn primary", "data-queue-apply": "", ...keyAttrs("queue-apply", named(`Apply (${count})`, "Apply: one passkey signs every staged setting and override; the runner sets each through queue.py")), on: {click: apply}}, icon("bi-send-check"), `Apply (${count})`)].filter(Boolean);
  }
