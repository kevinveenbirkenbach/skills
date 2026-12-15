  const queueControls = {drawer: null, ladder: null, dragged: null, why: "", pauseMenu: false, pauseStaged: {}, pauseHours: ""};

  function reloadControls() {
    window.setTimeout(() => {
      queueTab.at = 0;
      fetchQueue();
    }, 3000);
  }

  /**
   * @returns {HTMLElement} Rules › Queue › Strategy (334, decision 3): one button per shipped strategy, the active one
   * pressed and the staged one marked, the strategy line (`Custom (from <name>)` once a value left its preset) and the
   * order rule; a pick stages `config set strategy <name>`, which the apply bar signs with every other staged value.
   */
  function strategySection() {
    const cards = QueueControls.strategies(queueTab.data, queueTab.staged);
    const pick = (id) => {
      queueTab.staged.strategy = id;
      drawQueue();
    };
    const order = queueTab.data && queueTab.data.strategy ? queueTab.data.strategy.order : null;
    return h("section", {class: "queue-group", "data-group": "strategy", "aria-label": "Strategy"}, h("h3", {}, "Strategy"),
      h("p", {class: "muted", "data-strategy-line": ""}, QueueControls.strategyLine(queueTab.data)),
      h("div", {class: "segmented queue-strategies", role: "group", ...named("Queue strategy")}, cards.map((card) => h("button", {type: "button", "data-strategy": card.id,
        "aria-pressed": String(card.active), ...(card.staged ? {"data-staged": ""} : {}), ...named(card.label, card.hint), on: {click: () => pick(card.id)}}, card.label))),
      h("label", {class: "queue-setting"}, h("span", {class: "muted"}, "Order rule"),
        h("select", {class: "field", "data-order-rule": "", "aria-label": "Order rule: how jobs of equal priority line up", on: {change: (event) => {
          queueTab.staged["strategy.order"] = event.target.value;
          drawQueue();
        }}}, QueueControls.ORDER_RULES.map(([id, label]) => h("option", {value: id, selected: (queueTab.staged["strategy.order"] || order) === id}, label)))));
  }

  /**
   * @param ring - {colour, style, width}.
   * @returns {SVGElement} the ring preview in the profile's colour, line style and width (285, decision 11; 305 draws it).
   */
  function ringPreview(ring) {
    return s("svg", {class: "profile-ring", viewBox: "0 0 24 24", width: 24, height: 24, "aria-hidden": "true"},
      s("circle", {cx: 12, cy: 12, r: 9, fill: "none", ...QueueControls.stroke(ring)}));
  }

  function openDrawer(profile) {
    queueControls.drawer = profile ? {original: profile.name, draft: {name: profile.name, order: profile.order, admit: profile.admit, others: profile.others, ring: {...profile.ring}}}
      : {original: null, draft: {name: "", order: "keeps_rank", admit: "queue", others: "beside", ring: {colour: "#888888", style: "dotted", width: 1}}};
    drawQueue();
  }

  /**
   * @param profile - a profile of QueueControls.profiles().
   * @returns {HTMLElement} its card: the ring preview, the name and the generated sentence; a click opens the drawer.
   */
  function profileCard(profile) {
    return h("button", {type: "button", class: "card queue-profile", "data-profile": profile.name, ...named(profile.name, profile.sentence), on: {click: () => openDrawer(profile)}},
      ringPreview(profile.ring), h("strong", {}, revealed(profile.name)), h("span", {class: "muted queue-profile-sentence"}, profile.sentence));
  }

  /**
   * @param label - the knob's name.
   * @param choices - [[id, word, meaning]].
   * @param value - the draft's value.
   * @param set - (id) => void.
   * @returns {HTMLElement} one knob as a segmented switch with the meaning of its value beside it.
   */
  function profileKnob(label, choices, value, set) {
    return h("div", {class: "queue-setting", "data-knob": label.toLowerCase()}, h("span", {class: "muted"}, label),
      h("div", {class: "segmented", role: "group", ...named(label)}, choices.map(([id, word, meaning]) => h("button", {type: "button", "data-value": id, "aria-pressed": String(value === id),
        ...named(`${label}: ${word}`, meaning), on: {click: () => set(id)}}, word))),
      h("span", {class: "queue-meaning"}, (choices.find(([id]) => id === value) || [null, null, ""])[2]));
  }

  /**
   * @returns {HTMLElement|null} the profile drawer: name, the order, admission and others knobs, the look (colour, line
   * style, width), a live ring and sentence preview, one passkey save, a remove for an own profile; null while closed.
   */
  function profileDrawer() {
    const open = queueControls.drawer;
    if (!open) {
      return null;
    }
    const {draft, original} = open;
    const listed = QueueControls.profiles(queueTab.data);
    const problem = QueueControls.draftProblem(draft, original, listed.map((p) => p.name), listed);
    const set = (patch) => {
      Object.assign(draft, patch);
      drawQueue();
    };
    const look = (patch) => set({ring: {...draft.ring, ...patch}});
    const save = async () => {
      if (!problem && (await signQueue([QueueControls.profileArgv(draft, original)], `Save profile ${draft.name}`))) {
        queueControls.drawer = null;
        reloadControls();
      }
      drawQueue();
    };
    const remove = async () => {
      if (await signQueue([["priority", "profile", "rm", original]], `Remove profile ${original}`)) {
        queueControls.drawer = null;
        reloadControls();
      }
      drawQueue();
    };
    const preset = original && QueueControls.PRESETS.includes(original);
    return h("aside", {class: "card stack queue-profile-drawer", "data-drawer": original || "new", role: "dialog", "aria-label": `Profile ${original || "new"}`},
      h("label", {class: "queue-setting"}, h("span", {class: "muted"}, "Name"), h("input", {class: "field", type: "text", value: draft.name, disabled: Boolean(preset), "aria-label": "Profile name", "data-no-history": "a name is typed once",
        on: {change: (event) => set({name: event.target.value.trim()})}})),
      profileKnob("Order", QueueControls.ORDERS, draft.order, (id) => set({order: id})),
      profileKnob("Admission", QueueControls.ADMITS, draft.admit, (id) => set({admit: id})),
      profileKnob("Others", QueueControls.OTHERS, draft.others, (id) => set({others: id})),
      h("div", {class: "queue-setting", "data-knob": "look"}, h("span", {class: "muted"}, "Look"),
        h("input", {type: "color", value: draft.ring.colour, "aria-label": "Ring colour", on: {change: (event) => look({colour: event.target.value})}}),
        h("select", {class: "field", "aria-label": "Ring line style", on: {change: (event) => look({style: event.target.value})}}, QueueControls.STYLES.map((style) => h("option", {value: style, selected: draft.ring.style === style}, style))),
        h("input", {type: "range", min: QueueControls.WIDTHS[0], max: QueueControls.WIDTHS[1], step: 1, value: draft.ring.width, "aria-label": "Ring width in px", on: {input: (event) => look({width: Number(event.target.value)})}})),
      h("p", {class: "queue-profile-preview", "data-preview": ""}, ringPreview(draft.ring), h("span", {}, QueueControls.sentence(draft))),
      problem ? h("p", {class: "muted", "data-problem": ""}, problem) : null,
      h("div", {class: "sheet-foot"}, original && !preset ? h("button", {type: "button", class: "btn ghost", "data-profile-remove": original, ...named("Remove", "Remove: one passkey drops this profile; a rule still naming it keeps it"), on: {click: remove}}, icon("bi-trash"), "Remove") : null,
        h("span", {class: "spacer"}), h("button", {type: "button", class: "btn ghost", ...named("Close"), on: {click: () => {
          queueControls.drawer = null;
          drawQueue();
        }}}, "Close"),
        h("button", {type: "button", class: "btn primary", "data-profile-save": "", disabled: Boolean(problem), ...named("Save", "Save: one passkey signs queue.py priority profile set"), on: {click: save}}, icon("bi-send-check"), "Save")));
  }

  /**
   * @returns {HTMLElement} Rules › Queue › Profiles (285, decision 11): one card per profile with its ring and sentence,
   * a "+ New" card, the drawer of the opened one and a signed reset of the presets.
   */
  function profilesSection() {
    const listed = QueueControls.profiles(queueTab.data);
    const reset = async () => {
      if (await signQueue([["priority", "profile", "reset"]], "Reset the preset profiles")) {
        reloadControls();
      }
    };
    return h("section", {class: "queue-group", "data-group": "profiles", "aria-label": "Priority profiles"}, h("h3", {}, "Profiles"),
      h("div", {class: "queue-profiles"}, listed.map(profileCard),
        h("button", {type: "button", class: "card queue-profile", "data-profile-new": "", ...named("+ New", "New: opens an empty profile"), on: {click: () => openDrawer(null)}}, icon("bi-plus-lg"), "New")),
      profileDrawer(),
      h("button", {type: "button", class: "btn small ghost", "data-profiles-reset": "", ...named("Reset presets", "Reset presets: one passkey restores Absolute and Flexible; own profiles stay"), on: {click: reset}},
        icon("bi-arrow-counterclockwise"), "Reset presets"));
  }

  /**
   * @param row - a ladder row.
   * @param why - the step the Why? picker highlights, "" for none.
   * @returns {HTMLElement} its ladder rung: a lock for steps 1 to 3, 11 and 12; a drag handle and a switch for the soft
   * ones, which reorder and switch the staged ladder.
   */
  function ladderRung(row, why) {
    const rows = queueControls.ladder;
    const soft = !row.locked;
    const drag = soft ? {draggable: "true", on: {
      dragstart: () => {
        queueControls.dragged = row.step;
      },
      dragover: (event) => event.preventDefault(),
      drop: (event) => {
        event.preventDefault();
        queueControls.ladder = QueueControls.moved(rows, queueControls.dragged, row.step);
        queueControls.dragged = null;
        drawQueue();
      },
    }} : {};
    const hit = row.step === why;
    return h("li", {class: `queue-rung${hit ? " why" : ""}`, "data-step": row.step, "data-locked": String(row.locked), "aria-current": hit ? "step" : null, ...drag},
      soft ? h("span", {class: "queue-rung-handle", role: "img", ...named("Drag to reorder")}, "⠿") : h("span", {class: "queue-rung-lock", role: "img", ...named("Locked: safety and the operator's direct orders")}, "🔒"),
      h("span", {class: "queue-rung-meaning"}, row.meaning),
      soft ? h("input", {type: "checkbox", checked: row.on, "data-step-switch": row.step, "aria-label": `Switch ${row.step}`, on: {change: () => {
        queueControls.ladder = QueueControls.switched(rows, row.step);
        drawQueue();
      }}}) : null);
  }

  /**
   * @returns {HTMLElement} Rules › Queue › Priority ladder (335): the twelve steps below the profile cards, a preview of
   * the waiting jobs under the staged ladder, the Why? picker that highlights a job's deciding step and shows its trace
   * line, one passkey save and a Reset to today's order.
   */
  function ladderSection() {
    const listed = QueueControls.ladder(queueTab.data);
    queueControls.ladder = queueControls.ladder || listed;
    const rows = queueControls.ladder;
    const waiting = (state.queue_jobs || []).filter((job) => job.status === "waiting");
    const picked = waiting.find((job) => job.id === queueControls.why) || null;
    const changed = QueueControls.ladderText(rows) !== QueueControls.ladderText(listed);
    const sign = async (text, label) => {
      if (await signQueue([["config", "set", "priority_ladder", text]], label)) {
        queueControls.ladder = null;
        reloadControls();
      }
      drawQueue();
    };
    return h("section", {class: "queue-group", "data-group": "ladder", "aria-label": "Priority ladder"}, h("h3", {}, "Priority ladder"),
      h("ol", {class: "queue-ladder", "aria-label": "Steps deciding which job starts next"}, rows.map((row) => ladderRung(row, picked ? picked.ladder_step : ""))),
      h("p", {class: "muted", "data-ladder-preview": ""}, `Preview: ${QueueControls.preview(waiting, rows, state.agent_order || []).join(" → ") || "no waiting job"}`),
      h("label", {class: "queue-setting"}, h("span", {class: "muted"}, "Why?"), h("select", {class: "field", "data-why": "", "aria-label": "Why does this job wait where it waits?", on: {change: (event) => {
        queueControls.why = event.target.value;
        drawQueue();
      }}}, h("option", {value: ""}, "pick a waiting job"), waiting.map((job) => h("option", {value: job.id, selected: job.id === queueControls.why}, job.id)))),
      picked ? h("p", {class: "muted", "data-why-trace": ""}, (picked.trace || []).join(" · ")) : null,
      h("div", {class: "sheet-foot"}, h("button", {type: "button", class: "btn ghost", "data-ladder-reset": "", ...named("Reset", "Reset: one passkey restores today's order"),
        on: {click: () => sign(QueueControls.resetText(), "Reset the priority ladder")}}, icon("bi-arrow-counterclockwise"), "Reset"), h("span", {class: "spacer"}),
        h("button", {type: "button", class: "btn primary", "data-ladder-save": "", disabled: !changed, ...named("Save ladder", "Save: one passkey signs queue.py config set priority_ladder"),
          on: {click: () => sign(QueueControls.ladderText(rows), "Save the priority ladder")}}, icon("bi-send-check"), "Save")));
  }

  /**
   * @returns {HTMLElement|null} the swap and editor lines (327 decision 5) and, while one holds, the reason no grant
   * lands; null while the installed queue.py lists no swap.
   */
  function swapSection() {
    const swap = QueueControls.swapLine(queueTab.data);
    if (!swap) {
      return null;
    }
    return h("section", {class: "queue-group", "data-group": "swap", "aria-label": "Swap"}, h("h3", {}, "Swap"),
      h("p", {class: "muted", "data-swap-line": ""}, swap.line),
      swap.holding ? h("p", {class: "audit-warn", role: "status", "data-swap-hold": ""}, icon("bi-sign-stop"), swap.holding) : null);
  }

  /**
   * @returns {HTMLElement} the pause control of the queue tabs row (322, decisions 8 and 15): one ⏸ or ▶ icon button
   * that signs pause or resume, and a ▾ menu with who may pause, the three pass switches and, below a divider, "Pause
   * for…"; staged menu changes sign with one passkey. The menu opens as an overlay anchored to its button (362), so the
   * tabs row stays where it was.
   */
  function pauseControl() {
    const mark = QueueControls.pauseMark(queueTab.data, nowSeconds());
    const paused = mark !== null;
    const settings = QueueControls.pauseSettings(queueTab.data);
    const send = async (argvs, label) => {
      if (await signQueue(argvs, label)) {
        queueControls.pauseStaged = {};
        queueControls.pauseMenu = false;
        reloadControls();
      }
      drawQueue();
    };
    const stage = (key, value) => {
      if (value === settings[key]) {
        delete queueControls.pauseStaged[key];
      } else {
        queueControls.pauseStaged[key] = value;
      }
      drawQueue();
    };
    const value = (key) => (Object.hasOwn(queueControls.pauseStaged, key) ? queueControls.pauseStaged[key] : settings[key]);
    const staged = Object.entries(queueControls.pauseStaged);
    const menu = queueControls.pauseMenu ? h("div", {class: "menu-box end queue-pause-menu", role: "menu", "aria-label": "Pause settings"},
      h("fieldset", {}, h("legend", {}, "Who may pause"), QueueControls.WHO.map(([id, label]) => h("label", {}, h("input", {type: "radio", name: "pause-who", value: String(id), checked: value("who") === id,
        "data-pause-who": String(id), on: {change: () => stage("who", id)}}), label))),
      h("fieldset", {}, h("legend", {}, "What passes a pause"), QueueControls.SWITCHES.map(([key, label]) => h("label", {}, h("input", {type: "checkbox", checked: value(key) === 1,
        "data-pause-switch": key, on: {change: (event) => stage(key, event.target.checked ? 1 : 0)}}), label))),
      staged.length ? h("button", {type: "button", class: "btn small primary", "data-pause-apply": "", ...named(`Apply (${staged.length})`, "Apply: one passkey signs every staged pause setting"),
        on: {click: () => send(staged.map(([key, v]) => ["config", "set", `pause.${key}`, String(v)]), "Pause settings")}}, `Apply (${staged.length})`) : null,
      h("hr", {}),
      h("label", {class: "queue-setting"}, h("span", {class: "muted"}, "Pause for…"), h("input", {class: "field", type: "text", inputmode: "decimal", value: queueControls.pauseHours, placeholder: "hours",
        "data-pause-hours": "", "data-no-history": "numeric", "aria-label": "Pause for hours", on: {change: (event) => {
          queueControls.pauseHours = event.target.value.trim();
        }}})),
      h("button", {type: "button", class: "btn small", "data-pause-for": "", disabled: paused, ...named("Pause for these hours", "Pause for: the pause lifts itself at the first poll after its end"),
        on: {click: () => /^\d+(\.\d{1,3})?$/.test(queueControls.pauseHours) && send([QueueControls.pauseArgv(false, queueControls.pauseHours)], `Pause for ${queueControls.pauseHours} h`)}}, "Pause")) : null;
    return h("div", {class: "queue-pause", "data-paused": String(paused)},
      h("button", {type: "button", class: "btn small ghost icon-only", "data-pause": paused ? "resume" : "pause",
        ...named(paused ? "Resume" : "Pause", paused ? `Resume: ${mark.title}` : "Pause: nothing new starts, running jobs finish; one passkey"),
        on: {click: () => send([QueueControls.pauseArgv(paused, null)], paused ? "Resume the queue" : "Pause the queue")}}, icon(paused ? "bi-play-fill" : "bi-pause-fill")),
      h("button", {type: "button", class: "btn small ghost icon-only", "data-pause-menu": "", "aria-expanded": String(queueControls.pauseMenu), ...named("Pause settings"),
        on: {click: () => {
          queueControls.pauseMenu = !queueControls.pauseMenu;
          drawQueue();
        }}}, icon("bi-caret-down-fill")), menu);
  }

  /**
   * @param {HTMLElement} slot the pause slot of the queue tabs row.
   * Hangs the open pause menu below its control, its right edge on the control's, shifted inside the window where that
   * would cut it off at either side.
   */
  function placePauseMenu(slot) {
    const box = slot.querySelector(".queue-pause-menu");
    if (!box) {
      return;
    }
    const shown = box.getBoundingClientRect();
    const edge = 8;
    const left = Math.max(edge, Math.min(shown.left, window.innerWidth - edge - shown.width));
    if (left !== shown.left) {
      box.style.right = "auto";
      box.style.left = `${left - slot.getBoundingClientRect().left}px`;
    }
  }
