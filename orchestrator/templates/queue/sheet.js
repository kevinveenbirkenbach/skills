  const queueTime = (ts) => (ts === null ? "–" : clock.format(stampOf(ts)));

  /**
   * @param {Object} job a row of state.queue_jobs.
   * @param {HTMLElement} box the sheet's pre that shows the tail.
   * @param {HTMLElement} status the line naming the exit code once the job ended.
   * Reads the masked tail (`/api/queue/log/tail`) every QueueTab.TAIL_MS while the sheet stays open, keeping the box at
   * its end until the operator scrolls up; a finished job's last read names its exit code and the reads stop.
   */
  function queueTail(job, box, status) {
    let timer = 0;
    let live = true;
    const read = async () => {
      const result = await sendJson("/api/queue/log/tail", {job: job.log});
      if (!live) {
        return;
      }
      if (!result.ok) {
        status.textContent = `No output: ${fail(result).join(" ")}`;
        return;
      }
      const follow = QueueTab.following(box.scrollTop, box.clientHeight, box.scrollHeight);
      showText(box, result.data.lines.join("\n"));
      if (follow) {
        box.scrollTop = box.scrollHeight;
      }
      if (result.data.done) {
        status.textContent = `Ended with exit code ${result.data.exit === null ? "–" : result.data.exit}`;
        return;
      }
      timer = window.setTimeout(read, QueueTab.TAIL_MS);
    };
    onSheetLeave(() => {
      live = false;
      window.clearTimeout(timer);
    });
    read();
  }

  /**
   * @param {Object} job a waiting row of state.queue_jobs, or a running one whose session is gone (475).
   * @returns {HTMLElement} Cancel… (240): a reason line and a Cancel button that stays disabled until the reason holds
   * a word; one passkey signs `queue.py cancel <id> --operator --reason <text>`, which calls the job's agent.
   */
  function queueCancel(job) {
    const reason = h("input", {class: "field", type: "text", maxlength: String(QueueTab.REASON_MAX), placeholder: "Why the agent's job leaves the queue", "data-no-history": "reason", ...named(`Reason to cancel ${job.id}`)});
    const go = h("button", {type: "button", class: "btn small danger", "data-cancel": job.id, disabled: true, ...named(`Cancel ${job.id}`, `Cancel ${job.id}: one passkey ${job.status === "active" ? "ends" : "removes"} it and calls its agent with the reason`), on: {click: async () => {
      const argv = QueueTab.cancelArgv(job.id, reason.value);
      if (argv && await signQueue([argv], `Cancel ${job.id}`)) {
        closeSheet();
        await load();
      }
    }}}, icon("bi-x-octagon"), "Cancel");
    reason.addEventListener("input", () => {
      go.disabled = QueueTab.cancelArgv(job.id, reason.value) === null;
    });
    return h("details", {class: "queue-cancel"}, h("summary", {class: "btn small ghost"}, "Cancel…"), h("div", {class: "queue-cancel-form"}, reason, go));
  }

  /**
   * @param {Object} card a card of QueueTab.cards().
   * @returns {HTMLElement} Assign to… (323 decision 10): the agent list without the task's worker; one passkey signs
   * `rasci.py set <task> --worker <name>` for the job's parent task, the same item the board entry sends; the job stays
   * with its holder. A job without a register task, or with a command or hotfix one, names why and sends nothing.
   */
  function queueAssign(card) {
    const refusal = QueueControls.assignRefusal(card.task);
    if (refusal) {
      return h("p", {class: "muted queue-assign", "data-assign": "refused"}, `Assign to…: ${refusal}.`);
    }
    const row = (state.tasks || []).find((entry) => entry.task === card.task);
    const names = QueueControls.assignTargets(state.claims, state.agent_order, row ? row.worker : "");
    const pick = h("select", {class: "field", ...named(`Assign ${card.task} to`)}, names.map((name) => h("option", {value: name}, name)));
    const go = h("button", {type: "button", class: "btn small primary", "data-assign": card.task, disabled: !names.length,
      ...named(`Assign ${card.task}`, "Assign the job's task: one passkey; the job stays with its holder"), on: {click: () => changeTasks([QueueControls.assignChange(card.task, pick.value)], `Assign ${card.task}`, null)}}, icon("bi-person-check"), "Assign");
    return h("details", {class: "queue-assign"}, h("summary", {class: "btn small ghost"}, "Assign to…"), h("div", {class: "queue-cancel-form"}, pick, go));
  }

  /**
   * @param {Object} card a card of QueueTab.cards().
   * @param {Object} job its row of state.queue_jobs, as the last load gave it.
   * @returns {HTMLElement[]} what the mini card (299) leaves to the sheet: per resource the need bar with its sliders
   * (240, 270), queued at, running since and the ETA in local clock time (≈ with its source as tooltip for a fallback,
   * 248), the time bar, the ring of a running job, and the foot with Apply (N) while a value is staged.
   */
  function queueSheetTune(card, job) {
    const now = nowSeconds();
    const shown = QueueTab.times(job, now);
    const active = card.status === "active";
    const resource = ([field, label]) => {
      const bar = card.bars.find((entry) => entry.label === label);
      return h("div", {class: "queue-tune", "data-tune": field}, bar ? queueBar(bar, active) : h("span", {class: "muted"}, label), ...queueSliders(job, field));
    };
    const eta = h("span", {class: "queue-eta", ...(shown.tip ? {title: shown.tip} : {}), ...(shown.approx ? {"data-approx": ""} : {})}, shown.end === null ? "–" : `${shown.approx ? "≈ " : ""}${queueTime(shown.end)}`);
    const times = [["queued", "Queued at", queueTime(shown.queued)], ["since", "Running since", queueTime(shown.since)], ["eta", "ETA", eta]];
    return [...QueueTab.FIELDS.map(resource),
      h("div", {class: "queue-tune", "data-tune": "cores"}, h("span", {class: "muted", "data-cores": ""}, QueueTab.coresText(job)),
        ...QueueTab.CORE_FIELDS.flatMap(([field]) => queueSliders(job, field))),
      h("dl", {class: "queue-card-facts queue-sheet-times"}, times.map(([key, term, value]) => [h("dt", {}, term), h("dd", {"data-time": key}, value)])),
      h("div", {class: "queue-tune"}, queueTimeBar(job, now), active ? queueRing(job, now) : null), queueCardFoot(job)].filter(Boolean);
  }

  /**
   * @param {Object} card a card of QueueTab.cards().
   * @param {Object} job its row of state.queue_jobs.
   * @param {number} waiting how many waiting cards the row holds.
   * Opens the whole job in the detail sheet (215, 248, 299): its badge, priority, the agent's face, its state, the
   * command chip, queueAwaited() of a row that waits for GitHub (474), queueSheetTune(), which repaintQueue() redraws while the sheet shows it, every row of
   * queueDetails() with Kind as a link to its Controls row and its slots slider (270), the live masked tail for a
   * job with a log, and for a waiting job queueWhyHere() (249), Start now, Jump, Barrier, the batch pick and Cancel…;
   * a running job has none of them, but Cancel… once its session is gone (475). Both end with queueAssign() (323) and the routing of the job's task
   * (packageRouting(), 332).
   */
  function queueSheet(card, job, waiting) {
    const tail = job.log ? h("pre", {class: "queue-tail", tabindex: "0", "aria-label": `Last lines of ${card.id}`}) : null;
    const status = h("p", {class: "muted queue-tail-status", role: "status"});
    const kind = h("span", {class: "queue-kind"}, h("button", {type: "button", class: "link", "data-open-kind": card.kind, ...named(card.kind, "Open this kind's row in the Controls table"), on: {click: () => {
      closeSheet();
      openKind(job);
    }}}, card.kind), ...queueSliders(job, "slots"));
    const waits = card.status === "waiting";
    const tune = h("div", {class: "stack queue-sheet-tune"});
    const fill = () => tune.replaceChildren(...queueSheetTune(card, (state.queue_jobs || []).find((row) => row.id === job.id) || job));
    fill();
    queueTab.tune = {box: tune, fill};
    const pick = h("label", {class: "queue-pick-label"}, h("input", {type: "checkbox", class: "queue-pick", checked: queueTab.selected.has(card.id), "aria-label": `Select ${card.id}`, on: {change: (event) => {
      if (event.target.checked) {
        queueTab.selected.add(card.id);
      } else {
        queueTab.selected.delete(card.id);
      }
      repaintQueue();
    }}}), "Batch");
    const more = QueueTab.ACTIONS.filter((action) => action.verb !== "override").map((action) => queueActionButton(action, () => [card.id], action.verb === "barrier" && Boolean(job.barrier)));
    openSheet(`Queue job ${card.id}`, h("div", {class: "stack queue-sheet", "data-job": card.id},
      h("div", {class: "queue-card-head"}, queueBadge(card, waiting), priorityBadge(job), agentFace(card.agent), card.task ? needsStampFor(card.task) : null,
        job.barrier ? h("span", {class: "queue-barrier", ...named("Barrier", "Barrier: no job behind it starts first")}, icon("bi-sign-stop")) : null, queueState(card)),
      card.command ? commandChip(card.command, "job-cmd") : null,
      tune,
      h("dl", {class: "queue-card-facts queue-sheet-facts"}, queueDetails(job).map(([term, value]) => [h("dt", {}, term), h("dd", {"data-term": term}, term === "Kind" ? kind : revealed(value))])),
      queueAwaited(job), tail, tail ? status : null,
      waits ? queueWhyHere(job) : null,
      waits ? h("div", {class: "actions queue-actions"}, startNow(job, START_NOW), ...more, pick, queueCancel(job)) : job.alone ? h("div", {class: "actions queue-actions"}, queueCancel(job)) : null,
      queueAssign(card), packageRouting(card.task || "")));
    if (tail) {
      queueTail(job, tail, status);
    }
  }

  /**
   * @param {Object} record an override record or null.
   * @returns {HTMLElement} the override or learned symbol of a value with the hub tooltip (270, decision 9).
   */
  function valueSymbol(record) {
    const kind = QueueTab.symbol(record);
    return h("span", {class: `queue-symbol is-${kind}`, "data-symbol": kind, ...named(QueueTab.SYMBOLS[kind].label, QueueTab.tooltip(record, nowSeconds()))}, icon(QueueTab.SYMBOLS[kind].icon));
  }

  function queueCardState(id) {
    queueTab.cards[id] = queueTab.cards[id] || {staged: {}, scopes: {}, duration: QueueTab.DEFAULT_DURATION};
    return queueTab.cards[id];
  }

  /**
   * @param {Object} job a row of state.queue_jobs.
   * @param {Object} spec an entry of QueueTab.sliders(job).
   * @returns {HTMLElement} the thin slider behind the value with a mark at the effective value, the symbol, the scope ▾
   * (kind, subkind or this job; the source layer preselected) and a reset beside an overridden value; dragging only stages.
   */
  function queueSlider(job, spec) {
    const mine = queueCardState(job.id);
    const scope = mine.scopes[spec.field] || QueueTab.defaultScope(job);
    const staged = mine.staged[spec.field];
    const shown = staged ? staged.value : spec.effective;
    const stage = (value) => {
      mine.staged[spec.field] = {value, scope};
      repaintQueue();
    };
    const pick = (value) => {
      mine.scopes[spec.field] = value;
      if (mine.staged[spec.field]) {
        mine.staged[spec.field].scope = value;
      }
      repaintQueue();
    };
    const reset = spec.override ? h("button", {type: "button", class: "btn small ghost icon-only", "data-reset": spec.override.id, ...named(`Reset ${spec.label}`, "Reset: the learned value applies again at the next poll"),
      on: {click: async () => {
        if (await signQueue([["overrides", "reset", spec.override.id]], `Reset ${spec.label} of ${job.id}`)) {
          await load();
        }
      }}}, icon("bi-arrow-counterclockwise")) : null;
    const mark = spec.max ? Math.min(100, (spec.effective / spec.max) * 100) : 0;
    return h("span", {class: `queue-slider${staged ? " staged" : ""}`, "data-slider": spec.field},
      h("span", {class: "queue-slider-track"}, h("input", {type: "range", min: spec.min, max: spec.max, step: spec.step, value: shown, "aria-label": `${spec.label} of ${job.id}`,
        on: {change: (event) => stage(Number(event.target.value))}}), h("span", {class: "queue-slider-mark", "--mark": `${mark}%`, "aria-hidden": "true"})),
      h("span", {class: "queue-slider-value"}, `${shown}${spec.unit ? ` ${spec.unit}` : ""}`), valueSymbol(spec.override),
      h("select", {class: "queue-scope", "aria-label": `Scope of ${spec.label}`, "data-tip": "Who the override applies to", on: {change: (event) => pick(event.target.value)}},
        spec.scopes.map((name) => h("option", {value: name, selected: name === scope}, name === "job" ? "this job" : name))), reset);
  }

  /**
   * @param {Object} job a row of state.queue_jobs.
   * @returns {HTMLElement|null} the card's foot (270, decision 8): one duration picker and Apply (N), whose one passkey
   * signs every staged value with that duration; null while nothing is staged.
   */
  function queueCardFoot(job) {
    const mine = queueCardState(job.id);
    const count = Object.keys(mine.staged).length;
    if (!count) {
      return null;
    }
    const apply = async () => {
      if (await signQueue(QueueTab.stagedArgvs(job, mine.staged, mine.duration), `Apply ${count} overrides of ${job.id}`)) {
        mine.staged = {};
        await load();
      }
      repaintQueue();
    };
    return h("div", {class: "queue-card-foot actions"},
      h("select", {class: "queue-duration", "aria-label": "How long the overrides hold", on: {change: (event) => {
        mine.duration = event.target.value;
      }}}, QueueTab.DURATIONS.map(([id, label]) => h("option", {value: id, selected: id === mine.duration}, label))),
      h("button", {type: "button", class: "btn ghost small", ...named("Discard", "Discard the staged values"), on: {click: () => {
        mine.staged = {};
        repaintQueue();
      }}}, icon("bi-arrow-counterclockwise")),
      h("button", {type: "button", class: "btn primary small", "data-card-apply": job.id, ...named(`Apply (${count})`, "Apply: one passkey signs every staged value with the chosen duration"), on: {click: apply}},
        icon("bi-send-check"), `Apply (${count})`));
  }

  /**
   * @param {Object} job a row of state.queue_jobs; the Controls sub-tab opens on its kinds page with its subkind's row,
   * else its kind's, scrolled into view.
   */
  function openKind(job) {
    queueTab.open = QueueTab.scopeName(job, "subkind");
    queueTab.page = "kinds";
    pickQueueSub("settings");
    window.setTimeout(() => {
      const row = document.querySelector(`[data-control="${CSS.escape(queueTab.open)}"]`);
      if (row) {
        row.scrollIntoView({block: "center"});
      }
    }, 0);
  }

  /**
   * @param {Object} job a row of state.queue_jobs.
   * @param {string} field slots, cpu, ram or disk.
   * @returns {HTMLElement[]} the slider of that field (270), [] for a job without learning.
   */
  function queueSliders(job, field) {
    return QueueTab.sliders(job).filter((spec) => spec.field === field).map((spec) => queueSlider(job, spec));
  }

  /**
   * @param {string} task a register task.
   * @param {boolean} pin whether to put the focus on its priority pin (`rasci.py set <task> --prio`).
   * Opens the task's sheet, signed as there; a task outside the register only gets a toast.
   */
  function openTaskOf(task, pin) {
    if (!(state.tasks || []).some((row) => row.task === task)) {
      toast(`Task ${task || "–"}`, ["The register holds no such task"], false);
      return;
    }
    closeSheet();
    taskSheet(task);
    if (pin) {
      window.setTimeout(() => {
        const field = document.querySelector('#sheet input[aria-label="Priority"]');
        if (field) {
          field.focus();
        }
      }, 0);
    }
  }

  /**
   * @param {string} name an agent.
   * Opens the Agent priority list with the focus on that agent's place, saved as today.
   */
  function openAgentRank(name) {
    closeSheet();
    openAgentOrder();
    orderDom.focus = `up:${name}`;
    orderDom.picked = name;
  }

  /**
   * @param {string} id a waiting queue job.
   * Shows the Now row with the focus on the job's card, which the operator drags before another waiting card of its
   * band (`queue.py move`).
   */
  function openDragOrder(id) {
    closeSheet();
    pickQueueSub("now");
    window.setTimeout(() => {
      const card = document.querySelector(`.queue-card[data-job="${CSS.escape(id)}"]`);
      if (card) {
        card.setAttribute("data-drag-hint", "");
        card.scrollIntoView({block: "center"});
        card.focus();
      }
    }, 0);
  }

  /**
   * @param {string} id a queue job.
   * @param {Object[]} [jobs] the rows the sheet counts the job among, the shown ones for a dial card; state.queue_jobs
   * without them.
   * Opens that job's sheet, the job a worktree line waits behind; nothing for a job the rows no longer hold.
   */
  function openQueueJob(id, jobs) {
    const rows = jobs || state.queue_jobs || [];
    const job = rows.find((row) => row.id === id);
    const cards = QueueTab.cards(rows);
    const card = cards.find((row) => row.id === id);
    if (job && card) {
      queueSheet(card, job, cards.filter((row) => row.status === "waiting").length);
    }
  }

  /**
   * @param {Object} step a step of QueueTab.steps().
   * @returns {HTMLElement} the step as a numbered sentence with its raw trace step as tooltip; with a control the
   * sentence is a link that opens it (249, decision 3): the task, its priority pin, the agent's place, the drag order
   * or the job ahead in the line.
   */
  function whyStep(step) {
    const opens = {task: () => openTaskOf(step.target, false), prio: () => openTaskOf(step.target, true), agent: () => openAgentRank(step.target),
      move: () => openDragOrder(step.target), job: () => openQueueJob(step.target)}[step.control];
    const words = opens ? h("button", {type: "button", class: "link queue-why-step", "data-opens": step.control, ...named(step.text, `${step.raw}: click to change it`), on: {click: opens}}, step.text) : h("span", {}, step.text);
    return h("li", {"data-step": step.key, title: step.raw}, words);
  }

  /**
   * @param {Object} job a waiting row of state.queue_jobs.
   * @returns {HTMLElement} the sheet's Why here (249): the sort keys as numbered sentences, each job ahead with its
   * deciding key, and what the job waits for now; without a trace no steps.
   */
  function queueWhyHere(job) {
    const found = QueueTab.why(job, state.queue_jobs);
    return h("section", {class: "stack queue-why-here", "aria-label": `Why here: ${job.id}`},
      h("h3", {}, "Why here"),
      found.steps.length ? h("ol", {class: "mini queue-why-steps"}, found.steps.map(whyStep)) : h("p", {class: "muted"}, "queue.py named no sort keys for this job"),
      h("h4", {}, "Jobs ahead"),
      found.ahead.length ? h("ul", {class: "mini queue-why-ahead"}, found.ahead.map((row) => h("li", {"data-ahead": row.id, "data-key": row.key},
        h("button", {type: "button", class: "link", ...named(row.headline, `Open ${row.id}`), on: {click: () => openQueueJob(row.id)}}, `#${row.position ?? "–"} ${revealed(row.headline)}`),
        h("span", {class: "muted"}, `: ${row.text}`)))) : h("p", {class: "muted"}, "No job waits ahead of it"),
      h("h4", {}, "Waits for now"),
      h("p", {class: "queue-why-now", title: found.now.raw}, found.now.text));
  }
