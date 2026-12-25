  const MACHINE_SCOPES = {queue: {parts: ["bands", "thermal", "nice"], title: "Machine band", tip: "the band, the thermal steps and Jobs nachrangig"},
    energy: {parts: ["epp", "inotify"], title: "Machine", tip: "the energy preference and the inotify watch limit"}};

  /**
   * @param {Object} band an entry of MachinePanel.BANDS.
   * @param {Function} change takes the band's next {lower, upper} whenever a thumb moved.
   * @returns {Object} {root, set}: root the band under its icon and one-line name, one track holding a lower and an
   * upper thumb, each a slider of its own aria-label; the arrows, Page Up and Down, Home and End move the focused
   * thumb, a press on the track takes the nearer thumb there and a drag moves it, and MachinePanel.moved() keeps the
   * lower thumb below the upper one. set(values, ceiling) shows values in place, {lower, upper} or null while no
   * limits.json applies, which disables both thumbs, under ceiling, MachinePanel.top() of the band's metric.
   */
  function machineBand(band, change) {
    let now = null;
    let ceiling = MachinePanel.PERCENT;
    let grabbed = null;
    const text = h("span", {class: "mach-value"}, "–");
    const span = h("span", {class: "mach-span"});
    const thumb = (edge) => {
      const words = `${band.name} ${edge}`;
      return h("span", {class: `mach-thumb ${edge}`, role: "slider", "data-edge": edge, "aria-orientation": "horizontal",
        ...named(words, `${words}: ${band.tip}`), "data-tip": `${words}: ${band.tip}`, on: {keydown: (event) => press(edge, event)}});
    };
    const thumbs = Object.fromEntries(MachinePanel.EDGES.map((edge) => [edge, thumb(edge)]));
    const paint = () => {
      text.textContent = now ? `${now.lower}–${now.upper} %` : "–";
      track.setAttribute("aria-disabled", String(!now));
      for (const edge of MachinePanel.EDGES) {
        const at = now ? now[edge] : edge === "lower" ? 0 : MachinePanel.PERCENT;
        const {min, max} = now ? MachinePanel.bounds(now, edge, ceiling) : {min: 0, max: MachinePanel.PERCENT};
        thumbs[edge].setAttribute("tabindex", now ? "0" : "-1");
        thumbs[edge].setAttribute("aria-disabled", String(!now));
        thumbs[edge].style.left = `${at}%`;
        thumbs[edge].setAttribute("aria-valuenow", String(at));
        thumbs[edge].setAttribute("aria-valuemin", String(min));
        thumbs[edge].setAttribute("aria-valuemax", String(max));
        thumbs[edge].setAttribute("aria-valuetext", now ? `${at} %` : "–");
      }
      span.style.left = now ? `${now.lower}%` : "0%";
      span.style.width = now ? `${now.upper - now.lower}%` : "0%";
    };
    const move = (next) => {
      if (next.lower === now.lower && next.upper === now.upper) {
        return;
      }
      now = next;
      paint();
      change(next);
    };
    const press = (edge, event) => {
      const next = now ? MachinePanel.keyed(now, edge, event.key, ceiling) : null;
      if (next) {
        event.preventDefault();
        move(next);
      }
    };
    const at = (event) => {
      const box = track.getBoundingClientRect();
      return MachinePanel.pointed((event.clientX - box.left) / (box.right - box.left));
    };
    const grab = (event) => {
      if (!now || event.button !== 0) {
        return;
      }
      event.preventDefault();
      const value = at(event);
      const held = event.target.getAttribute("data-edge");
      grabbed = held || MachinePanel.nearest(now, value);
      if (event.isTrusted) {
        track.setPointerCapture(event.pointerId);
      }
      thumbs[grabbed].focus();
      if (!held) {
        move(MachinePanel.moved(now, grabbed, value, ceiling));
      }
    };
    const drag = (event) => {
      if (grabbed && now) {
        move(MachinePanel.moved(now, grabbed, at(event), ceiling));
      }
    };
    const drop = () => {
      grabbed = null;
    };
    const track = h("span", {class: "mach-band", "data-band": band.metric, on: {pointerdown: grab, pointermove: drag, pointerup: drop, pointercancel: drop, lostpointercapture: drop}},
      h("span", {class: "mach-rail"}), span, thumbs.lower, thumbs.upper);
    paint();
    const set = (values, top) => {
      now = values;
      ceiling = top;
      paint();
    };
    return {set, root: h("div", {class: "mach-control", "data-control": band.metric, ...named(band.name, band.tip), "data-tip": band.tip},
      h("span", {class: "mach-name"}, icon(band.icon), h("span", {class: "mach-label"}, band.name)), text, track)};
  }

  /**
   * @returns {Object} {root, set}: the thermal steps of 410 decision 7, one whole-°C input per step, side and metric
   * under a head row of the metrics and one for polls, each named by its aria-label; an input MachinePanel.thermalSet()
   * refuses stays unstaged and is marked aria-invalid. set(data, now) shows now in place, each input bounded by the
   * thermal.json bounds data carries and empty for a metric its map lacks; without steps in data every input is
   * disabled.
   */
  function machineThermal() {
    const spec = MachinePanel.THERMAL;
    const fields = [];
    const field = (path, label) => {
      const words = `${label}: ${spec.tip}`;
      const input = h("input", {type: "number", class: "mach-num", step: "1", "data-path": path.join("."), ...named(label, words), "data-tip": words, on: {input: (event) => {
        const next = MachinePanel.thermalSet(machineView.now, machineView.data, path, event.target.value);
        input.setAttribute("aria-invalid", String(next === null));
        if (next !== null) {
          machineView.now = next;
        }
        machineStaged();
      }}});
      fields.push({path, input});
      return input;
    };
    const cell = (words) => h("span", {class: "mach-cell"}, words);
    const rows = MachinePanel.STEPS.flatMap((step) => MachinePanel.SIDES.flatMap((side) => [cell(`${step} ${side}`),
      ...MachinePanel.METRICS.map((metric) => field([step, side, metric], `${step} ${side} ${metric}`))]));
    const grid = h("div", {class: "mach-grid"}, cell("°C"), ...MachinePanel.METRICS.map(cell), ...rows, cell(MachinePanel.POLLS), field([MachinePanel.POLLS], MachinePanel.POLLS));
    const set = (data, now) => {
      for (const {path, input} of fields) {
        const polls = path[0] === MachinePanel.POLLS;
        const range = MachinePanel.bound(data, polls ? MachinePanel.POLLS : "temp_c");
        const value = !now.steps ? null : polls ? now.polls : now.steps[path[0]][path[1]][path[2]];
        input.value = typeof value === "number" ? String(value) : "";
        input.disabled = !now.steps;
        input.setAttribute("aria-invalid", "false");
        if (range) {
          input.setAttribute("min", String(range[0]));
          input.setAttribute("max", String(range[1]));
        }
      }
    };
    return {set, root: h("div", {class: "mach-control mach-thermal", "data-control": "thermal", ...named(spec.name, spec.tip), "data-tip": spec.tip},
      h("span", {class: "mach-name"}, icon(spec.icon), h("span", {class: "mach-label"}, spec.name)), grid)};
  }

  function machineNice() {
    const nice = MachinePanel.NICE;
    const box = h("input", {type: "checkbox", class: "mach-toggle", role: "switch", ...named(nice.name, nice.tip), "data-tip": nice.tip,
      on: {change: (event) => {
        machineView.now.nice = Boolean(event.target.checked);
        machineStaged();
      }}});
    const set = (on) => {
      box.checked = on;
    };
    return {set, root: h("label", {class: "mach-control", "data-control": "nice", ...named(nice.name, nice.tip), "data-tip": nice.tip},
      h("span", {class: "mach-name"}, icon(nice.icon), h("span", {class: "mach-label"}, nice.name)), box)};
  }

  function machineEpp() {
    const epp = MachinePanel.EPP;
    let listed = null;
    const select = h("select", {class: "mach-select", "aria-label": epp.name, on: {change: (event) => {
      machineView.now.epp = event.target.value;
      machineStaged();
    }}});
    const root = h("div", {class: "mach-control", "data-control": "epp", "aria-label": epp.name},
      h("span", {class: "mach-name"}, icon(epp.icon), h("span", {class: "mach-label"}, epp.name)), select);
    const set = (data, value) => {
      const tip = data.epp_ready ? epp.tip : epp.missing;
      const choices = data.epp_choices.length ? data.epp_choices : data.epp ? [data.epp] : [];
      if (choices.join("\n") !== listed) {
        listed = choices.join("\n");
        select.replaceChildren(...choices.map((choice) => h("option", {value: choice}, choice)));
      }
      select.value = value || "";
      select.disabled = !data.epp_ready;
      select.setAttribute("data-tip", tip);
      root.setAttribute("data-tip", tip);
    };
    return {set, root};
  }

  /**
   * @returns {Object} {root, set}: the inotify watch limit of 418 decision 3, one dropdown of MachinePanel.watchChoices();
   * a pick stages it as a number, which Save sends to the hub, which adds the set_inotify card. set(data, value) shows
   * value, disabled while the hub reports set_inotify not installed, its tooltip saying so.
   */
  function machineInotify() {
    const spec = MachinePanel.INOTIFY;
    let listed = null;
    const select = h("select", {class: "mach-select", "aria-label": spec.name, on: {change: (event) => {
      machineView.now.inotify = Number(event.target.value);
      machineStaged();
    }}});
    const root = h("div", {class: "mach-control", "data-control": "inotify", "aria-label": spec.name},
      h("span", {class: "mach-name"}, icon(spec.icon), h("span", {class: "mach-label"}, spec.name)), select);
    const set = (data, value) => {
      const tip = data.inotify_ready ? spec.tip : spec.missing;
      const choices = MachinePanel.watchChoices(data).map(String);
      if (choices.join("\n") !== listed) {
        listed = choices.join("\n");
        select.replaceChildren(...choices.map((choice) => h("option", {value: choice}, choice)));
      }
      select.value = value === null ? "" : String(value);
      select.disabled = !data.inotify_ready;
      select.setAttribute("data-tip", tip);
      root.setAttribute("data-tip", tip);
    };
    return {set, root};
  }

  function machineStaged() {
    const dom = machineView.steer;
    if (dom) {
      dom.save.hidden = MachinePanel.changes(machineView.data, machineView.now) === null;
    }
  }

  /**
   * @param {string} scope a MACHINE_SCOPES key.
   * @returns {Object} the controls of that scope: {bands?, thermal?, nice?, epp?, inotify?}, each built once.
   */
  function machineParts(scope) {
    const wanted = MACHINE_SCOPES[scope].parts;
    const bands = () => MachinePanel.BANDS.map((band) => machineBand(band, (next) => {
      machineView.now[band.metric] = next;
      machineStaged();
    }));
    const makers = {bands, thermal: machineThermal, nice: machineNice, epp: machineEpp, inotify: machineInotify};
    return Object.fromEntries(wanted.map((part) => [part, makers[part]()]));
  }

  /**
   * @param {Object} data the /api/machine answer.
   * Shows data in the machine controls in view, Tasks › Queue › Controls (band, thermal steps, Jobs nachrangig; 334
   * decision 3, 410 decision 7) or Controls › Machine (energy preference), while MachinePanel.rebuild() allows it:
   * built on the first draw, set in place on every later one, so a poll neither moves a staged value nor takes the
   * focus or a held thumb.
   */
  function drawMachineControls(data) {
    const dom = machineView.steer;
    if (!dom || !MachinePanel.rebuild(dom.drawn, data, machineView.now)) {
      return;
    }
    dom.drawn = data;
    machineView.now = {...MachinePanel.initial(data), ...machineView.kept};
    machineView.kept = {};
    if (!dom.parts) {
      dom.parts = machineParts(dom.scope);
      dom.controls.replaceChildren(...[...(dom.parts.bands || []), dom.parts.thermal, dom.parts.nice, dom.parts.epp, dom.parts.inotify].filter(Boolean).map((part) => part.root));
    }
    const now = machineView.now;
    const parts = dom.parts;
    (parts.bands || []).forEach((part, index) => part.set(now[MachinePanel.BANDS[index].metric], MachinePanel.top(data, MachinePanel.BANDS[index].metric)));
    [["thermal", () => parts.thermal.set(data, now)], ["nice", () => parts.nice.set(now.nice)], ["epp", () => parts.epp.set(data, now.epp)], ["inotify", () => parts.inotify.set(data, now.inotify)]]
      .forEach(([part, set]) => parts[part] && set());
    machineStaged();
  }

  /**
   * @param {Object} data a fresh /api/machine answer.
   * @returns {Object} the data the panel keeps: data, unless the controls stage a change against the data they were
   * built from, which then stays and takes only data's gauge readings; after machineStale() data itself, the bands
   * re-based on it and the staged steps, polls, toggle and preference carried over (MachinePanel.unbanded()).
   */
  function machineAdopted(data) {
    const view = machineView;
    if (view.rebase) {
      view.rebase = false;
      view.kept = view.now ? MachinePanel.unbanded(view.data, view.now) : {};
      view.now = null;
      if (view.steer) {
        view.steer.drawn = null;
      }
      return data;
    }
    return view.now && MachinePanel.changes(view.data, view.now) ? {...view.data, ...MachinePanel.live(data)} : data;
  }

  /**
   * @param {Object} result a refused /api/machine/sign or /api/machine answer.
   * @returns {boolean} whether it was the 409 of bands built on limits another save has replaced: the toast names it
   * and the next fetch re-bases the bands on the limits in force, keeping the staged steps, polls, toggle and preference.
   */
  function machineStale(result) {
    return limitsReplaced(result, "Machine", () => {
      machineView.rebase = true;
      fetchMachine();
    });
  }

  async function saveMachine() {
    const change = MachinePanel.changes(machineView.data, machineView.now);
    if (!change || machineView.saving) {
      return;
    }
    machineView.saving = true;
    try {
      const looser = Boolean(change.limits) && Limits.loosened(change.limits, machineView.data.limits).length > 0;
      const signed = await signedProof("/api/machine/sign", change, "Machine", machineStale, MachinePanel.signed(change, looser));
      if (signed === null) {
        return;
      }
      const result = await sendJson("/api/machine", {...change, proof: signed.proof});
      if (!result.ok || !result.data) {
        if (!machineStale(result)) {
          toast("Machine: not saved", fail(result), false);
        }
        return;
      }
      machineView.asked += 1;
      machineView.data = result.data;
      if (machineView.steer) {
        machineView.steer.drawn = null;
      }
      toast("Machine", ["Saved"], true);
      drawMachine();
    } finally {
      machineView.saving = false;
    }
  }

  /**
   * @param {string} [scope] a MACHINE_SCOPES key: "energy" for the Controls › Machine leaf (313, the energy preference
   * since 334 decision 3 and the inotify watch limit of 418), "queue" for Tasks › Queue › Controls (one dual-thumb slider per band, the thermal
   * steps and polls of 410 decision 7 and "Jobs nachrangig").
   * @returns {Element} the panel with its controls and one Save, hidden until a value changed; the queue panel is kept
   * while it stays the one in view, so a queue redraw keeps its staged values.
   */
  function machineControls(scope = "energy") {
    const kept = machineView.steer;
    if (kept && kept.scope === scope && scope === "queue") {
      return kept.panel;
    }
    const spec = MACHINE_SCOPES[scope];
    const controls = h("div", {class: "mach-controls"});
    const save = h("button", {type: "button", class: "btn small primary icon-only mach-save", hidden: true, ...named("Save", `Save: one passkey signs every change of ${spec.tip}`), on: {click: saveMachine}}, icon("bi-floppy"));
    const panel = h("section", {class: "card mach-panel", "data-machine-scope": scope, "aria-label": spec.title},
      h("div", {class: "row mach-head"}, h("h3", {}, spec.title), h("span", {class: "spacer"}), save), controls);
    machineView.steer = {scope, controls, save, panel, drawn: null, parts: null};
    machinePoll();
    return panel;
  }
