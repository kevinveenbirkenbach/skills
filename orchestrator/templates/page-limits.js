  const LIMIT_LABEL = {gap: 3, inset: 4, step: 64};
  const LIMIT_SHOWN_KEY = "kvb-orchestrator.limit-levels";
  const LIMIT_HINTS = {steer: "Drag it, or focus it and press the arrow keys, to stage a new value.", shown: "Controls › Rules › Limits moves it."};
  const limitView = {data: null, busy: false, asked: 0, metric: "cpu", dom: null, staged: {}, drag: null, saving: false, shown: null, sheet: null, cells: [], bound: false};

  const limitsHeld = () => (limitView.data ? limitView.data.limits || limitView.data.profiles.balanced : null);
  const limitShownOf = (value) => Object.fromEntries(Limits.SHOWN.map((level) => [level, !(value && value[level] === false)]));
  const limitTotals = () => (limitView.data ? limitView.data.totals || null : null);

  /**
   * @returns {Object} per level of Limits.SHOWN whether its lines show, read once from this browser's store.
   */
  function limitShown() {
    if (limitView.shown === null) {
      limitView.shown = limitShownOf(stored(LIMIT_SHOWN_KEY, null));
    }
    return limitView.shown;
  }

  function drawLimits() {
    drawLimitLeaf();
    drawResources();
  }

  /**
   * @returns {Object|null} Limits.review() of the staged values against the limits the lines show, null while the
   * limits are not loaded.
   */
  function limitReview() {
    const base = limitsHeld();
    return base ? Limits.review(base, limitView.data.limits, limitView.staged, limitTotals()) : null;
  }

  function limitValue(metric, level) {
    const key = `${metric}.${level}`;
    return Object.hasOwn(limitView.staged, key) ? limitView.staged[key] : limitsHeld()[metric][level];
  }

  /**
   * @param {string} metric one of Limits.METRICS.
   * @param {string} level one of Limits.LEVELS.
   * @param {number|Object} value the level to stage, a bare percent or {value, unit}; the level the lines show
   * unstages it.
   */
  function stageLimit(metric, level, value) {
    const base = limitsHeld();
    const key = `${metric}.${level}`;
    if (!base) {
      return;
    }
    if (Limits.same(value, base[metric][level])) {
      delete limitView.staged[key];
    } else {
      limitView.staged[key] = value;
    }
  }

  /**
   * @param {string} metric one of Limits.METRICS.
   * @param {string} level one of Limits.LEVELS.
   * @param {number} shared a percent of the metric's current total.
   * Stages that percent in the unit the level holds now, so a dragged or stepped line keeps its unit.
   */
  function stageShare(metric, level, shared) {
    const next = Limits.inUnit(metric, shared, Limits.entryOf(limitValue(metric, level)).unit, limitTotals());
    if (next !== null) {
      stageLimit(metric, level, next);
    }
  }

  /**
   * @param {string} metric one of Limits.METRICS.
   * @param {string} level one of Limits.LEVELS.
   * @param {string} unit one of Limits.UNITS[metric].
   * Stages the level switched to unit, converted at the current total; a total it needs that is unknown keeps it.
   */
  function switchLimitUnit(metric, level, unit) {
    const next = Limits.converted(metric, limitValue(metric, level), unit, limitTotals());
    if (next !== null) {
      stageLimit(metric, level, next);
    }
    drawLimits();
  }

  /**
   * @param {boolean} [fresh] fetch even while another fetch is in flight, whose answer then lands nowhere. While values
   * are staged an answer brings only the live target, and the limits and base the staged values were built on stay.
   */
  async function fetchLimits(fresh) {
    if (limitView.busy && !fresh) {
      return;
    }
    limitView.asked += 1;
    const asked = limitView.asked;
    limitView.busy = true;
    try {
      const response = await fetch("/api/limits", {cache: "no-store"});
      const data = response.ok ? await response.json() : null;
      if (data && asked === limitView.asked) {
        limitView.data = limitView.data && Object.keys(limitView.staged).length ? {...limitView.data, target: data.target} : data;
      }
    } catch {
      ui.offline = true;
    }
    if (asked === limitView.asked) {
      limitView.busy = false;
      drawLimits();
    }
  }

  /**
   * @returns {Object} the bar of staged lines: {root, note, error, save, discard}; Save sends every staged value in one
   * request, Discard drops them all.
   */
  function limitStageBar() {
    const note = h("span", {class: "muted limit-stage-note"});
    const error = h("span", {class: "limit-error", role: "alert", hidden: true});
    const discard = h("button", {type: "button", class: "btn small ghost limit-discard", title: "Discard: drop every staged value, the lines return to the limits in force", on: {click: discardStaged}}, "Discard");
    const save = h("button", {type: "button", class: "btn small primary limit-save", on: {click: saveStaged}}, "Save");
    return {root: h("div", {class: "limit-stage", role: "group", "aria-label": "Staged limits", hidden: true}, note, error, discard, save), note, error, save, discard};
  }

  function pickLimitMetric(metric) {
    limitView.metric = metric;
    drawLimits();
  }

  function showLevel(level, on) {
    limitView.shown = {...limitShown(), [level]: on};
    keep(LIMIT_SHOWN_KEY, limitView.shown);
    drawLimits();
  }

  /**
   * @param {Object} bar a limitStageBar().
   * @param {Object|null} review limitReview().
   */
  function drawLimitStage(bar, review) {
    const count = review ? review.changes.length : 0;
    const broken = review ? review.broken : null;
    bar.root.hidden = count === 0 && !broken;
    bar.save.textContent = `Save ${count} change${count === 1 ? "" : "s"}`;
    bar.save.disabled = count === 0 || Boolean(broken) || limitView.saving;
    bar.discard.disabled = limitView.saving;
    bar.save.title = broken ? `Not possible: ${broken.words}` : review && review.loose.length ? "Save: one passkey signature covers every looser value of this batch" : "Save: tighter values save without the passkey";
    bar.note.textContent = review ? `${review.changes.map(Limits.said).join(", ")}${review.loose.length ? " · passkey" : ""}` : "";
    bar.error.hidden = !broken;
    bar.error.textContent = broken ? broken.words : "";
  }

  function drawLimitCells() {
    const held = limitsHeld();
    for (const {input, unit} of limitView.cells) {
      const metric = input.getAttribute("data-metric");
      const level = input.getAttribute("data-level");
      const value = limitValue(metric, level);
      const entry = Limits.entryOf(value);
      const moved = !Limits.same(value, held[metric][level]);
      input.setAttribute("class", `limit-cell${moved ? " moved" : ""}`);
      input.setAttribute("data-unit", entry.unit);
      input.setAttribute("aria-label", `${Limits.NAMES[metric]} ${Limits.LEVEL_NAMES[level]} in ${Limits.UNIT_NAMES[entry.unit]}`);
      input.max = entry.unit === Limits.PERCENT ? "100" : "";
      input.title = `${Limits.NAMES[metric]} ${Limits.LEVEL_NAMES[level]}${moved ? ` was ${Limits.shown(held[metric][level])}` : ""}: ${Limits.meaning(level)}`;
      if (input !== document.activeElement) {
        input.value = Number.isFinite(entry.value) ? String(entry.value) : "";
      }
      if (unit && unit !== document.activeElement) {
        unit.value = entry.unit;
      }
    }
  }

  /**
   * @param data - the limits view.
   * @returns the words marking the metrics the hub cannot check without their total (data.unverified) as unverifiable,
   * since only the watch knows whether their levels are in force; "" when there is none.
   */
  function unverifiedNote(data) {
    const open = data && Array.isArray(data.unverified) ? data.unverified : [];
    return open.length ? `${open.map((metric) => Limits.NAMES[metric] || metric).join(", ")} levels unverifiable: the hub knows no total for them, so only the watch knows whether they are in force` : "";
  }

  /**
   * @param {SVGElement} node a limit line's group.
   * @param {Object} frame a chart frame: {svg, top, bottom, right}.
   * @param {Function} y maps a percent to the chart's y.
   * @param {boolean} steer whether the line stages values (Controls › Rules › Limits) or only shows the level in force
   * (Resources).
   * Draws the line at the percent of its level at the current total: solid at the level in force, dashed with the new
   * and the old level once a steered line moved; the label names the level in its own unit.
   */
  function limitPaint(node, frame, y, steer) {
    const metric = node.getAttribute("data-metric");
    const level = node.getAttribute("data-level");
    const totals = limitTotals();
    const held = limitView.data.limits[metric][level];
    const value = steer ? limitValue(metric, level) : held;
    const shared = Limits.share(metric, value, totals);
    const heldShare = Limits.share(metric, held, totals);
    const moved = !Limits.same(value, held);
    const words = `${Limits.NAMES[metric]} ${Limits.LEVEL_NAMES[level]}`;
    const at = fixed(y(shared));
    const brief = (entry) => (Limits.entryOf(entry).unit === Limits.PERCENT ? String(Limits.entryOf(entry).value) : Limits.shown(entry));
    const label = `${Limits.LEVEL_NAMES[level]} ${brief(value)}${moved ? ` (was ${brief(held)})` : ""}`;
    node.setAttribute("class", `res-limit ${level}${moved ? " moved" : ""}`);
    node.setAttribute("data-value", String(shared));
    node.setAttribute("data-unit", Limits.entryOf(value).unit);
    node.setAttribute("aria-label", words);
    if (steer) {
      node.setAttribute("aria-valuenow", String(shared));
      node.setAttribute("aria-valuetext", moved ? `${Limits.shown(value)}, was ${Limits.shown(held)}` : Limits.shown(value));
    }
    const was = moved && heldShare !== null ? s("line", {class: "res-limit-was", x1: RESOURCE.left, x2: fixed(frame.right), y1: fixed(y(heldShare)), y2: fixed(y(heldShare))}) : null;
    const parts = [
      s("title", {}, `${words} ${Limits.shown(value)}${moved ? ` (was ${Limits.shown(held)})` : ""}: ${Limits.meaning(level)}. ${steer ? LIMIT_HINTS.steer : LIMIT_HINTS.shown}`),
      was,
      steer ? s("line", {class: "res-limit-hit", x1: RESOURCE.left, x2: fixed(frame.right), y1: at, y2: at}) : null,
      s("line", {class: "res-limit-mark", x1: RESOURCE.left, x2: fixed(frame.right), y1: at, y2: at}),
      s("text", {x: fixed(frame.right - LIMIT_LABEL.inset - Limits.LEVELS.indexOf(level) * LIMIT_LABEL.step), y: fixed(y(shared) - LIMIT_LABEL.gap), "text-anchor": "end"}, label),
    ];
    node.replaceChildren(...parts.filter(Boolean));
  }

  /**
   * @param {Object} frame a chart frame: {svg, top, bottom, right}.
   * @param {Function} y maps a percent to the chart's y.
   * @param {Function} line builds the group of one level: (metric, level) to an SVG element.
   * Draws the live target and the shown levels of the picked metric; nothing while no limits.json applies.
   */
  function limitMarks(frame, y, line) {
    const data = limitView.data;
    if (!data || !data.limits) {
      return;
    }
    const metric = limitView.metric;
    const name = Limits.NAMES[metric];
    const shown = limitShown();
    const target = Limits.TARGETED.includes(metric) && data.target ? data.target[metric] : null;
    if (typeof target === "number" && shown.target) {
      const at = fixed(y(target));
      frame.svg.append(s("g", {class: "res-target", "data-metric": metric, "data-value": String(target)}, s("title", {}, `${name} target ${target.toFixed(1)} %: ${Limits.meaning("target")}`),
        s("line", {x1: RESOURCE.left, x2: fixed(frame.right), y1: at, y2: at}), s("text", {x: RESOURCE.left + LIMIT_LABEL.inset, y: fixed(y(target) - LIMIT_LABEL.gap)}, `target ${Math.round(target)}`)));
    }
    for (const level of Limits.LEVELS.filter((entry) => shown[entry] && Limits.share(metric, data.limits[metric][entry], limitTotals()) !== null)) {
      frame.svg.append(line(metric, level));
    }
  }

  /**
   * @param {Object} frame the chart frame of resourceFrame().
   * @param {Function} y maps a percent to the chart's y.
   * Draws the levels in force on the Resources Hardware chart, read-only: Controls › Rules › Limits moves them.
   */
  function limitLines(frame, y) {
    if (!resourceView.show.limits) {
      return;
    }
    limitMarks(frame, y, (metric, level) => {
      const node = s("g", {"data-metric": metric, "data-level": level, "data-line": level});
      limitPaint(node, frame, y, false);
      return node;
    });
  }

  /**
   * @param {Object} result a refused answer of /api/limits, /api/machine or their sign routes.
   * @param {string} label what the toast names.
   * @param {Function} reload drops the staged values and fetches the limits in force.
   * @returns {boolean} whether result is the hub's 409 for limits another save replaced, shown here with its reason.
   */
  function limitsReplaced(result, label, reload) {
    if (result.status !== 409) {
      return false;
    }
    toast(`${label}: not saved`, result.data && result.data.reason ? [result.data.reason] : fail(result), false);
    reload();
    return true;
  }

  /**
   * @param {Object} next valid limits to save.
   * @param {string} label what the passkey prompt and the toast name.
   * @returns {Promise<boolean>} whether the hub saved them: a value that stays or tightens saves at once, a looser one
   * only once the passkey signs the whole object in one assertion; a canceled passkey sends nothing and keeps the old
   * values and the staged ones; next built on limits another save replaced since is refused, which drops the staged
   * values and loads the limits in force (limitsReplaced()).
   */
  async function saveLimits(next, label) {
    const {limits: held, base} = limitView.data;
    const loose = Limits.loosened(next, held);
    const words = !loose.length ? label : held ? `${label}: loosens ${loose.map(Limits.said).join(", ")}` : `${label}: the first limits.json`;
    const stale = (result) => limitsReplaced(result, label, () => {
      limitView.staged = {};
      fetchLimits(true);
    });
    const signed = await signedProof("/api/limits/sign", {limits: next, base}, words, stale, [SignItems.items.limits(next)]);
    if (signed === null) {
      return false;
    }
    const result = await sendJson("/api/limits", {limits: next, base, proof: signed.proof});
    if (!result.ok || !result.data) {
      if (!stale(result)) {
        toast(`${label}: not saved`, fail(result), false);
      }
      return false;
    }
    limitView.asked += 1;
    limitView.busy = false;
    limitView.data = result.data;
    limitView.staged = {};
    toast(label, [loose.length ? "Signed and saved to limits.json" : "Saved to limits.json"], true);
    drawLimits();
    return true;
  }

  async function saveStaged() {
    const review = limitReview();
    if (!review || review.broken || !review.changes.length || limitView.saving) {
      return;
    }
    limitView.saving = true;
    drawLimits();
    const count = review.changes.length;
    await saveLimits(review.next, `Save ${count} limit change${count === 1 ? "" : "s"} (${review.changes.map(Limits.said).join(", ")})`);
    limitView.saving = false;
    drawLimits();
  }

  function discardStaged() {
    limitView.staged = {};
    drawLimits();
  }

  async function chooseProfile(id, label) {
    const data = limitView.data;
    if (data && !limitView.saving && Limits.profileOf(data.limits, data.profiles) !== id) {
      await saveLimits(data.profiles[id], `Profile ${label}`);
    }
  }

  function openLimits() {
    const data = limitView.data;
    const held = limitsHeld();
    if (!held) {
      return;
    }
    limitView.cells = [];
    const cell = (metric, level) => {
      const entry = Limits.entryOf(limitValue(metric, level));
      const input = h("input", {type: "number", class: "limit-cell", min: 0, step: "any", value: String(entry.value), "data-metric": metric, "data-level": level, "data-unit": entry.unit, "aria-label": `${Limits.NAMES[metric]} ${Limits.LEVEL_NAMES[level]} in ${Limits.UNIT_NAMES[entry.unit]}`, on: {input: () => {
        stageLimit(metric, level, Limits.levelOf(input.valueAsNumber, Limits.entryOf(limitValue(metric, level)).unit));
        drawLimits();
      }}});
      const units = Limits.UNITS[metric];
      const unit = units.length > 1 ? h("select", {class: "limit-unit", "data-metric": metric, "data-level": level, "aria-label": `${Limits.NAMES[metric]} ${Limits.LEVEL_NAMES[level]} unit`, title: "Unit: switching converts the value at the current total", on: {change: () => switchLimitUnit(metric, level, unit.value)}},
        units.map((name) => h("option", {value: name}, Limits.UNIT_NAMES[name]))) : null;
      if (unit) {
        unit.value = entry.unit;
      }
      limitView.cells.push({input, unit});
      return h("td", {}, h("span", {class: "limit-pair"}, input, unit));
    };
    const rows = Limits.METRICS.map((metric) => h("tr", {"data-metric": metric, "data-unverified": String((data.unverified || []).includes(metric))}, h("th", {scope: "row", title: Limits.measures(metric)}, Limits.NAMES[metric]), Limits.LEVELS.map((level) => cell(metric, level))));
    limitView.sheet = limitStageBar();
    openSheet("Limits", h("div", {class: "stack limits-sheet"},
      h("p", {class: "muted"}, data.limits ? `limits.json in the council directory, ${Limits.ORDER} per metric in percent of the current total. Each value has its unit: percent, GB free (a lower level means more GB free) or busy cores; switching it converts the value at the current total. A changed value is staged beside the lines; Save sends them all, and a looser one needs the passkey.` :"No limits.json yet, so the queue config applies: the table shows Balanced, and the first save needs the passkey."),
      data.why ? h("p", {class: "limit-error", role: "alert"}, revealed(data.why)) : null,
      unverifiedNote(data) ? h("p", {class: "limit-error limit-unverified", role: "status"}, unverifiedNote(data)) : null,
      typeof data.totals_age === "number" ? h("p", {class: "muted limit-totals-age"}, `Totals ${Math.round(data.totals_age)} s old, as the last watch to measure published them: they convert units and check the order, never whether a change loosens.`) : null,
      h("div", {class: "table-wrap"}, h("table", {class: "limits-table", "aria-label": "Limits"},
        h("thead", {}, h("tr", {}, h("th", {scope: "col"}, "Metric"), Limits.LEVELS.map((level) => h("th", {scope: "col", "data-level": level, title: Limits.meaning(level)}, Limits.LEVEL_NAMES[level])))),
        h("tbody", {}, rows))),
      limitView.sheet.root), false);
    drawLimits();
  }
