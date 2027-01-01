  const navButtons = new Map();

  function tabButton(id, label) {
    const own = id === "tasks";
    const badge = Object.hasOwn(state.badges, id) || id === Leaks.TAB ? h(own ? "a" : "span", {class: "badge", hidden: true, href: own ? Nav.hashOf("match", null) : null}) : null;
    const running = own ? h("a", {class: "badge badge-running", hidden: true, href: Nav.hashOf("tasks", "queue")}) : null;
    const button = h("button", {type: "button", id: `tab-${id}`, class: "icon-only tab-button", "aria-controls": "main", ...named(label, Shortcuts.hint(Shortcuts.goOf(id), label)), on: {click: () => go(id, null)}}, icon(Nav.ICONS[id]), own ? null : badge);
    navButtons.set(id, {button, badge, running});
    return own ? [button, h("span", {class: "badge-pill"}, badge, running)] : button;
  }

  document.getElementById("tabs").append(...Nav.TABS.map(([id, label]) => tabGroup(id, label, tabButton(id, label))));

  function measure() {
    document.documentElement.style.setProperty("--head", `${document.getElementById("head").offsetHeight}px`);
    document.documentElement.style.setProperty("--dock", `${document.getElementById("dock").offsetHeight}px`);
  }

  function go(screen, view) {
    const path = Nav.hashOf(screen, view || ui.views[screen] || null);
    const hash = screen === "tasks" ? TaskQuery.hashWith(path, taskView.q) : path;
    if (window.location.hash === hash) {
      apply();
    } else {
      window.location.hash = hash;
    }
  }

  function apply() {
    const route = Nav.route(window.location.hash, homePins().length);
    if (route.redirect) {
      window.history.replaceState(null, "", route.redirect);
    }
    if (route.filter) {
      pickStreamView(route.filter);
    }
    ui.screen = route.screen;
    if (route.view) {
      ui.views[route.screen] = route.view;
    }
    if (route.screen === "tasks" && Object.hasOwn(route, "q")) {
      adoptTaskQuery(route.q);
    }
    const show = () => {
      render(true);
      if (route.open) {
        window.setTimeout(() => homeOpen(route.open, route.screen, HOME_TRIES), 0);
      }
    };
    if (drawn.screen) {
      fadeTransition(show);
    } else {
      show();
    }
  }

  const viewShift = {running: false, updating: false};
  const FADES_SKIPPED = ["AbortError", "TimeoutError"];

  /**
   * @returns {string} what a browser needs unchanged from the start of a View Transition to its first frame: the size of
   * the window and whether the page shows. It skips the fade otherwise, and on a hidden page, with the InvalidStateError
   * of a real fault.
   */
  const viewPlace = () => `${window.innerWidth}x${window.innerHeight} ${document.visibilityState}`;

  /**
   * @param {Function} run changes the DOM.
   * @param {Element} [box] the one container run changes. Only box is then captured, through the swap-box class, while
   * swap-scope takes the root out of the transition: a captured element takes no clicks until the transition ends,
   * so the rest of the page stays live. Without box the whole page is captured.
   * @returns {Promise} settles once run has changed the DOM. Inside a View Transition, so what leaves fades out; at once
   * without the API, under prefers-reduced-motion and while another transition runs, whose live new view then shows
   * the change. A fade that the next one, a busy machine, a resized window or a hidden page skips stays quiet, since run has
   * changed the DOM.
   */
  function fadeTransition(run, box) {
    if (!document.startViewTransition || calm.matches || viewShift.running) {
      run();
      return Promise.resolve();
    }
    viewShift.running = true;
    viewShift.updating = true;
    if (box) {
      document.documentElement.classList.add("swap-scope");
      box.classList.add("swap-box");
    }
    const place = viewPlace();
    const shift = document.startViewTransition(run);
    const updated = () => {
      viewShift.updating = false;
    };
    shift.updateCallbackDone.then(updated, updated);
    const done = () => {
      viewShift.running = false;
      if (box) {
        document.documentElement.classList.remove("swap-scope");
        box.classList.remove("swap-box");
      }
    };
    shift.finished.then(done, done);
    shift.ready.catch((error) => {
      const unseen = document.visibilityState === "hidden" || viewPlace() !== place;
      if (!FADES_SKIPPED.includes(error.name) && !(error.name === "InvalidStateError" && unseen)) {
        throw error;
      }
    });
    return shift.updateCallbackDone;
  }

  function signature() {
    if (ui.screen === "agents") {
      return JSON.stringify([ui.views.agents]);
    }
    return JSON.stringify(ui.screen === "artifacts" || ui.screen === "tasks" || ui.screen === "resources" ? [ui.views[ui.screen]] : ui.screen === "rules" ? [state.rules, state.schedules] : []);
  }

  function screenOf() {
    return {home: homeScreen, stream: streamScreen, inbox: tasksScreen, match: matchScreen, rules: rulesScreen, radio: radioScreen, audit: auditScreen, agents: agentsScreen, artifacts: artifactsScreen, tasks: tasksScreen, resources: resourcesScreen, data: dataScreen, leaks: leaksScreen, harbour: harbourScreen}[ui.screen]();
  }

  function render(force) {
    for (const [id, {button}] of navButtons) {
      button.setAttribute("aria-current", ui.screen === id || (!navButtons.has(ui.screen) && Nav.tabOf(ui.screen) === id) ? "page" : "false");
    }
    const sig = signature();
    if (force || drawn.screen !== ui.screen || drawn.sig !== sig) {
      graphDom = null;
      stream.dom = null;
      tree.dom = null;
      inboxDom = null;
      inboxSig = "";
      taskView.dom = null;
      matchView.dom = null;
      const main = document.getElementById("main");
      main.setAttribute("aria-labelledby", `tab-${ui.screen}`);
      PageBar.begin(ui.screen);
      main.replaceChildren(screenOf());
      PageBar.show();
      fitDock();
      const fit = ["tasks", "inbox", "match", "resources"].includes(ui.screen) || (["agents", "artifacts"].includes(ui.screen) && !["tree", "hierarchy", "packages"].includes(ui.views[ui.screen]));
      document.body.classList.toggle("fit", fit);
      document.body.classList.toggle("pane", !fit);
      drawn.screen = ui.screen;
      drawn.sig = sig;
      if (g3.host && !g3.host.isConnected) {
        dispose3d();
      }
    }
    stage();
    drawSpawn();
    drawCloudBoard();
    drawHome();
    drawHierarchy(force);
    drawToolbar();
    drawInbox();
    drawGrant();
    drawRadio();
    drawTasks();
    drawMatch(false);
    drawChoices();
    drawLeaks();
    drawHarbour();
    drawStatus();
    tick();
    placePopup();
  }

  /**
   * @param {string} id the dock banner.
   * @param {Object[]} entries {agent, session} per flagged session (hooks_down() or deaf_agents()).
   * @param {string} prefix the words before each agent name, one line per agent.
   * @param {string} restart what the hand menu asks for each named agent, its preselected owner.
   * @param {Function} extra returns the controls after the hand menu, built only when the lines change.
   */
  function drawAgents(id, entries, prefix, restart, extra) {
    const banner = document.getElementById(id);
    const owned = entries.map(({agent}) => [agent, `${prefix} ${agent}`]);
    const text = owned.map(([, line]) => line).join("\n");
    if (banner.alarm === text) {
      return;
    }
    banner.alarm = text;
    banner.hidden = !text;
    banner.replaceChildren(...(text ? [h("p", {class: "text", title: text}, text), handMenu(`${restart}\n${text}`, handOwners(restart, owned)), ...extra()] : []));
  }

  function drawAgentMode() {
    const mark = document.getElementById("agent-mode");
    const view = state.agent_modes;
    if (!mark || !view) {
      return;
    }
    const tip = AgentMode.summary(view);
    if (mark.dataset.tip === tip && mark.dataset.tone === view.worst) {
      return;
    }
    mark.dataset.tone = view.worst;
    mark.dataset.tip = tip;
    mark.setAttribute("aria-label", tip.split("\n")[0]);
    mark.hidden = view.worst === "none";
    mark.replaceChildren(icon(AgentMode.glyph(view.worst)));
  }

  /**
   * @param {number} count the Tasks count: every Match card waiting on the operator.
   * @param {number} cli how many of them are CLI only, which only operator.py run in a terminal answers.
   * @param {number} claude how many of them only their dialog in Claude answers.
   * @returns {string} the count split for its tooltip, as "3 to decide · 1 open in Claude · 2 CLI only".
   */
  const tasksBadgeWords = (count, cli, claude) => [`${count - cli - claude} to decide`, claude ? `${claude} open in Claude` : "", cli ? `${cli} CLI only` : ""].filter(Boolean).join(" · ");

  /**
   * @param {Object[]|undefined} jobs the queue's jobs, state.queue_jobs.
   * @returns {Object} {running, words} for the running half of the Tasks pill (357): running the jobs in the running
   * state; words them and the waiting ones, as "5 queue jobs running, 19 waiting", "" while none runs.
   */
  const queueRunCount = (jobs) => {
    const of = (status) => (jobs || []).filter((job) => job.status === status).length;
    const running = of("active");
    return {running, words: running ? `${running} queue ${running === 1 ? "job" : "jobs"} running, ${of("waiting")} waiting` : ""};
  };

  /**
   * @param {Element} badge the card half of the Tasks pill, which opens Match; a half whose count is 0 hides (357).
   * @param {Element} running its running half, which opens Tasks › Queue.
   * @param {number} count the Match cards waiting on the operator.
   * @param {number} cli how many of them are CLI only.
   */
  function drawTasksPill(badge, running, count, cli) {
    const queue = queueRunCount(state.queue_jobs);
    const split = tasksBadgeWords(count, cli, Math.min(count - cli, state.tasks_claude));
    const words = [count ? split : "", queue.words].filter(Boolean).join(" · ") || split;
    badge.setAttribute("aria-label", `${count} open operator ${count === 1 ? "task" : "tasks"}: open Match`);
    badge.setAttribute("data-tip", `${words}: open Match`);
    running.textContent = `▶${queue.running}`;
    running.hidden = queue.running === 0;
    running.setAttribute("aria-label", `${queue.words}: open Tasks › Queue`);
    running.setAttribute("data-tip", `${words}: open Tasks › Queue`);
  }

  function drawStatus() {
    drawAgentMode();
    for (const [id, count] of Object.entries(state.badges)) {
      const {badge, running} = navButtons.get(id);
      const cli = id === "tasks" ? Math.min(count, Number(state.tasks_cli) || 0) : 0;
      badge.textContent = String(count);
      badge.hidden = count === 0;
      badge.className = `badge${id === "tasks" && count > cli ? " urgent" : ""}`;
      if (running) {
        drawTasksPill(badge, running, count, cli);
      }
    }
    const banner = document.getElementById("mayday");
    const silence = state.silence;
    const alarm = silence ? `MAYDAY · ${dash(silence.by)}: ${silence.text}` : "";
    if (banner.alarm !== alarm) {
      banner.alarm = alarm;
      banner.hidden = !silence;
      banner.replaceChildren(...(silence ? [h("p", {class: "text", title: alarm}, alarm), handMenu(alarm), iconBtn("bi-x-octagon", "cancel", "btn small", () => confirmAct("clear-mayday", []), "cancel: end the mayday (radio.py clear)")] : []));
    }
    const down = document.getElementById("runner-down");
    if (down.hidden === Boolean(state.runner_down)) {
      down.hidden = !state.runner_down;
      down.replaceChildren(...(state.runner_down ? [h("p", {class: "text", title: RUNNER_DOWN}, RUNNER_DOWN), handMenu(RUNNER_DOWN)] : []));
    }
    drawNeedsBadge();
    drawLeakAlert();
    drawAgents("hooks-down", state.hooks_down || [], "hooks not loaded in", HOOKS_RESTART,
      () => [iconBtn("bi-plug", "Restore agent hooks", "btn small", () => connectRow("hooks"), "adds a CLI row: make install and make orchestrator-hook run in your terminal")]);
    drawAgents("radio-deaf", state.deaf || [], "radio deaf:", DEAF_RESTART, () => []);
    const gap = document.getElementById("not-reachable");
    const gapText = (state.unreachable || []).map(({agent, row}) => `not reachable: ${agent} · ${row}`).join("\n");
    if (gap.alarm !== gapText) {
      gap.alarm = gapText;
      gap.hidden = !gapText;
      gap.replaceChildren(...(gapText ? [h("p", {class: "text", title: gapText}, gapText), handMenu(gapText)] : []));
    }
    const unsigned = document.getElementById("signing-off");
    const unsignedText = state.signing && state.signing.passkey === "off" ? state.signing.warning : "";
    if (unsigned.alarm !== unsignedText) {
      unsigned.alarm = unsignedText;
      unsigned.hidden = !unsignedText;
      unsigned.replaceChildren(...(unsignedText ? [h("p", {class: "text", title: unsignedText}, unsignedText), iconBtn("bi-shield-lock", "Switch passkey signing on", "btn small", () => switchSigning(false), "switch passkey signing on again: needs no signature")] : []));
      const badge = document.getElementById("signing-badge");
      badge.hidden = !unsignedText;
      badge.replaceChildren(...(unsignedText ? [h("button", {type: "button", class: "pill", "data-tone": "bad", title: `${unsignedText} Click to switch it on again; that needs no signature.`,
        "aria-label": "Passkey signing is off: switch it on", on: {click: () => switchSigning(false)}}, state.signing.effective === "off" ? "Passkey off" : "Passkey off: no effect")] : []));
    }
    drawTitle();
    window.setTimeout(measure, 0);
  }

  function drawTitle() {
    document.title = `${settings.channels.title && state.badges.tasks ? `(${state.badges.tasks}) ` : ""}Orchestrator`;
  }

  function toggleLeitstand() {
    const on = !document.body.classList.contains("leitstand");
    document.body.classList.toggle("leitstand", on);
    if (on && document.documentElement.requestFullscreen && !document.fullscreenElement) {
      document.documentElement.requestFullscreen().catch(() => null);
    }
    if (!on && document.fullscreenElement) {
      document.exitFullscreen().catch(() => null);
    }
    window.setTimeout(measure, 50);
  }
