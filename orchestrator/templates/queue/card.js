  const queueState = (card) => pill(card.status === "active" ? "running" : "waiting", card.status === "active" ? "ok" : "info");

  /**
   * @param {Object} card a card of QueueTab.cards().
   * @param {number} waiting how many waiting cards the row holds.
   * @returns {HTMLElement} the round position badge (240): ▶ for a running job, #n for a waiting one, its tooltip the
   * place in the queue.
   */
  function queueBadge(card, waiting) {
    const mark = QueueTab.badge(card, waiting);
    return h("span", {class: "queue-badge", "data-badge": mark.text, role: "img", ...named(mark.title)}, mark.text);
  }

  /**
   * @param {Object} bar an entry of QueueTab.bars().
   * @param {boolean} running whether the job runs, so its share is already booked and its delta reads neutral.
   * @returns {HTMLElement} the bar of a resource row in the job sheet (240, 299): need against free, the delta red,
   * orange or green by its tone.
   */
  function queueBar(bar, running) {
    return h("span", {class: "queue-bar", "data-resource": bar.key, "data-tone": running ? "booked" : bar.tone, title: bar.text},
      h("span", {class: "queue-bar-label"}, bar.label), h("span", {class: "queue-bar-need"}, bar.need), h("span", {class: "queue-bar-free muted"}, `of ${bar.free}`),
      h("span", {class: "queue-bar-delta"}, bar.delta));
  }

  /**
   * @param {Object} job a row of state.queue_jobs.
   * @param {number} now epoch seconds.
   * @returns {HTMLElement} the time bar (248, decision 4): one coloured part per QueueTab.bar() part on the card's own
   * scale, the overrun red, read out in its tooltip.
   */
  function queueTimeBar(job, now) {
    const shown = QueueTab.bar(job, now);
    return h("span", {class: "queue-time", role: "img", ...named(shown.text), "data-parts": shown.parts.map((part) => part.part).join(" ")},
      shown.parts.map((part) => h("span", {class: "queue-time-part", "data-part": part.part, "--share": `${part.share}%`})));
  }

  /**
   * @param {Object} job a running row of state.queue_jobs.
   * @param {number} now epoch seconds.
   * @returns {HTMLElement} the filled ring of the action slot (248, decision 5) with its percent in the middle; past the
   * ETA 100 % with a red edge; without an ETA an indeterminate ring that turns.
   */
  function queueRing(job, now) {
    const shown = QueueTab.ring(job, now);
    const words = shown.spin ? "Runs; no ETA yet" : `${shown.percent} % of its expected run${shown.over ? ", past its ETA" : ""}`;
    return h("span", {class: "queue-ring", role: "progressbar", "aria-valuemin": "0", "aria-valuemax": "100", ...(shown.spin ? {"data-spin": ""} : {"aria-valuenow": String(shown.percent), "data-percent": String(shown.percent)}),
      ...(shown.over ? {"data-over": ""} : {}), "--ring": String(shown.spin ? 25 : shown.percent), ...named(`Progress of ${job.id}`, words)},
    h("span", {class: "queue-ring-text"}, shown.spin ? "" : `${shown.percent}%`));
  }

  /**
   * @param {Object} card a waiting card of QueueTab.cards().
   * @param {Object} target the card it is dropped on.
   * Signs `queue.py move <id> --before <id>` with one passkey for a drop inside the band; a canceled passkey or a drop
   * elsewhere changes nothing, and the new order shows with the next refresh.
   */
  async function queueDrop(card, target) {
    const argv = QueueTab.moveArgv(card, target);
    if (argv && await signQueue([argv], `Move ${card.id} before ${target.id}`)) {
      await load();
    }
  }

  /**
   * @param {string} verb one of QueueTab.ACTIONS' verbs.
   * @param {string[]} ids the waiting jobs it acts on, in grant order.
   * @param {boolean} lift for a barrier: lift it.
   * @param {string} mode for Start now: absolute from its arrow, else flexible (285, decision 5).
   * @returns {Promise<void>} one passkey assertion signs the batch (265); the selection clears once the runner has it.
   * Start now marks every id asked right after the passkey (askOverride(), 249). A batch with nothing to send toasts
   * why instead (actRefused()); the jobs repaint in the Queue tab and in the pinned Home tile alike.
   */
  async function queueAct(verb, ids, lift, mode) {
    const words = `${lift ? "Lift barrier" : QueueTab.ACTIONS.find((action) => action.verb === verb).label}${mode === "absolute" ? ", absolute" : ""}`;
    if (actRefused(verb, ids, `${words} ${ids.join(" ")}`)) {
      return;
    }
    const batch = QueueTab.batchArgv(verb, ids, state.queue_jobs, lift);
    const argv = verb === "override" ? QueueTab.startArgv(batch.slice(1), mode) : batch;
    const label = `${words} ${batch.slice(1).filter((id) => id !== "--lift").join(" ")}`;
    if (verb === "override" ? await askOverride(argv, label, () => null) : await signQueue([argv], label)) {
      queueTab.selected.clear();
      await load();
    }
    repaintQueue();
  }

  /**
   * @param {Object} action an entry of QueueTab.ACTIONS.
   * @param {function(): string[]} ids the ids the button acts on.
   * @param {boolean} lift whether a barrier button lifts.
   * @returns {HTMLElement} the icon button: no text label, the hub tooltip and an aria-label name it (265). The Start
   * now of one card also carries data-start and, while its override is asked, the asked look (249); once the queue
   * holds the override it looks disabled and a click only toasts why. Start now is a split button (285, decision 5):
   * its main part is the green one and starts flexible, the arrow beside it absolute.
   */
  function queueActionButton(action, ids, lift) {
    const label = lift ? "Lift barrier" : action.label;
    const one = action.verb === "override" && ids().length === 1 ? ids()[0] : null;
    const signed = one !== null && Boolean((state.queue_jobs || []).find((job) => job.id === one && job.override));
    const look = action.verb === "override" ? "primary" : "ghost";
    const button = h("button", {type: "button", class: `btn small ${look} icon-only queue-action`, "data-action": action.verb, ...(lift ? {"data-lift": ""} : {}), ...(one ? {"data-start": one} : {}), ...(signed ? {"aria-disabled": "true"} : {}),
      ...named(label, lift ? "Lift barrier: jobs behind it may start first again" : signed ? `${one}: Start now is signed; it starts once the live guard and the disk allow` : action.hint),
      on: {click: (event) => {
        event.stopPropagation();
        queueAct(action.verb, ids(), lift, "flexible");
      }}}, icon(action.icon));
    if (one !== null && askedOf(one) === "asked") {
      showAsked(button, START_NOW.asked);
    }
    if (action.verb !== "override") {
      return button;
    }
    return h("span", {class: "queue-split", "data-split": ids().join(" ")}, button, startArrow(ids(), START_NOW, signed, (mode) => queueAct(action.verb, ids(), lift, mode)));
  }

  /**
   * @param {Object} card a card of QueueTab.cards().
   * @returns {Object} the drag handlers of a waiting card (the drag order, 240 and 249): it drags, and a waiting card
   * of its band takes the drop; {} for a running card.
   */
  function queueDragging(card) {
    return card.status !== "waiting" ? {} : {
      dragstart: (event) => {
        queueTab.dragged = card;
        event.dataTransfer.setData("text/plain", card.id);
        event.dataTransfer.effectAllowed = "move";
      },
      dragend: () => {
        queueTab.dragged = null;
      },
      dragover: (event) => {
        if (QueueTab.moveArgv(queueTab.dragged, card)) {
          event.preventDefault();
          event.dataTransfer.dropEffect = "move";
        }
      },
      drop: (event) => {
        event.preventDefault();
        const dragged = queueTab.dragged;
        queueTab.dragged = null;
        queueDrop(dragged, card);
      },
    };
  }

  /**
   * @param {Object} card a card of QueueTab.cards().
   * @param {Object} job its row of state.queue_jobs.
   * @param {number} waiting how many waiting cards the row holds.
   * @param {Object} [moving] {arrive, leave}: the ms the card's arrival or leave has played (300, QueueTab.motion()); a
   * leaving card is inert and goes through vanish() once its slide ends.
   * @returns {HTMLElement} the mini card (299): QueueTab.mini()'s six parts only, the agent's stamp (stampFace(), 312),
   * which opens the agent, the headline on one line, the status dot, the time bar, the reason on one line with the whole of it as
   * tooltip, and on a waiting card Start now as its split icon (285); everything else is the card's tooltip
   * (QueueTab.tip()) and the sheet. A click or Enter on the card outside its controls opens queueSheet(); a waiting
   * card drags inside its band (queueDragging()).
   */
  function queueCard(card, job, waiting, moving) {
    const now = nowSeconds();
    const parts = QueueTab.mini(card, job, now, waiting);
    const motion = moving || {};
    const leaving = typeof motion.leave === "number";
    const arriving = typeof motion.arrive === "number";
    const played = leaving ? motion.leave : arriving ? motion.arrive : null;
    const open = (event) => {
      if (!event.target.closest("button, input, select, a, label, summary, .queue-slider")) {
        queueSheet(card, job, waiting);
      }
    };
    const tip = QueueTab.tip(card, job, now, waiting, queueTime).map(revealed).join("\n");
    const start = parts.start ? queueActionButton(QueueTab.ACTIONS.find((action) => action.verb === "override"), () => [card.id], false) : null;
    const classes = ["queue-card", card.status === "active" && !leaving ? "is-working" : "", arriving ? "is-arriving" : "", leaving ? "is-leaving" : ""].filter((name) => name).join(" ");
    return h("li", {class: classes, "data-job": card.id, "data-status": card.status, "data-band": card.band, ...(job.barrier ? {"data-barrier": ""} : {}), tabindex: leaving ? "-1" : "0", "aria-haspopup": "dialog",
      ...named(revealed(parts.title), tip), ...(leaving ? {inert: "", "aria-hidden": "true"} : {}), ...(played === null ? {} : {"--played": `-${Math.round(played)}ms`}),
      draggable: parts.start && !leaving ? "true" : null, on: leaving ? {animationend: (event) => event.target === event.currentTarget && vanish(event.currentTarget)} : {...queueDragging(card), click: open,
        animationend: (event) => event.target === event.currentTarget && event.animationName === "queue-arrive" && event.currentTarget.classList.remove("is-arriving"), keydown: (event) => {
        if (event.key === "Enter" && event.target === event.currentTarget) {
          event.preventDefault();
          queueSheet(card, job, waiting);
        }
      }}},
      h("div", {class: "queue-card-head"}, h("span", {class: "queue-part", "data-mini": "face"}, stampFace(parts.face, agentFace)), h("strong", {class: "queue-headline", "data-mini": "title"}, revealed(parts.title)),
        h("span", {class: "queue-dot", "data-mini": "dot", "data-state": parts.dot.state, ...(parts.dot.priority ? {"data-priority": parts.dot.priority} : {}), role: "img", ...named(parts.dot.label)})),
      h("div", {class: "queue-part", "data-mini": "bar"}, queueTimeBar(job, now)),
      h("div", {class: "queue-card-line"}, h("p", {class: "queue-reason", "data-mini": "reason", title: parts.reason.full}, queueAwaited(job) || parts.reason.text), start ? h("span", {class: "queue-part", "data-mini": "start"}, start) : null));
  }

  /**
   * @param {Object[]} jobs state.queue_jobs.
   * @returns {HTMLElement|null} the batch bar while waiting rows are ticked: the three icon buttons act on all of them
   * under one passkey assertion (265), a barrier lifting when every ticked job carries one.
   */
  function queueBatchBar(jobs) {
    const ids = jobs.filter((job) => job.status === "waiting" && queueTab.selected.has(job.id)).map((job) => job.id);
    if (!ids.length) {
      return null;
    }
    const lifted = ids.every((id) => jobs.find((job) => job.id === id).barrier);
    return h("div", {class: "queue-batch actions", role: "toolbar", "aria-label": `${ids.length} selected jobs`}, h("span", {class: "muted"}, `${ids.length} selected`),
      QueueTab.ACTIONS.map((action) => queueActionButton(action, () => ids, action.verb === "barrier" && lifted)));
  }

  /**
   * @returns {HTMLElement|null} the pause mark (322 decision 7) the Row head, the Clock centre and the Home strip share:
   * ⏸ with the minutes since and the end of a duration pause, who paused and that Resume lifts it as its tooltip; null
   * while the queue runs.
   */
  function queuePauseBadge() {
    const paused = QueueControls.pauseMark(queueTab.data, nowSeconds());
    return paused ? h("span", {class: "queue-paused", "data-paused": "", role: "img", ...named(paused.title)}, paused.text) : null;
  }

  /**
   * @param {Object|null} card QueueTab.next() of the row.
   * @param {Object[]} jobs state.queue_jobs.
   * @returns {HTMLElement|null} the strip above the row as symbols with tooltips (299): the next job in line on one line,
   * why it waits and its three bars (240) in its tooltip, the host CPU outside the queue (259) and the band gauge of the
   * room priority jobs leave the others (285) with its mark; null while none of them is there.
   */
  function queueHeadStrip(card, jobs) {
    const line = QueueTab.outside(jobs);
    const room = QueueTab.priorityRoom(jobs, queueTab.data);
    const pause = queuePauseBadge();
    if (!card && !line && !room && !pause) {
      return null;
    }
    const why = card ? [card.detail && card.detail !== card.reason ? `${card.reason}: ${card.detail}` : card.reason, ...card.bars.filter((bar) => bar.tone !== "unknown").map((bar) => bar.text)] : [];
    const next = card ? [h("span", {class: "queue-next-mark", role: "img", ...named("Next in line")}, icon("bi-skip-end-fill")),
      h("strong", {class: "queue-headline", title: [revealed(card.headline), ...why].join("\n")}, revealed(card.headline))] : [];
    const gauge = room ? h("span", {class: "queue-room", "data-room": room.held ? "held" : "room", role: "img", ...named(room.text)},
      h("span", {class: "queue-room-gauge", "aria-hidden": "true"}, h("span", {class: "queue-room-fill", "--share": `${room.share ?? 0}%`})),
      h("span", {class: "queue-room-text"}, room.held ? `🔒 ${room.absolute}` : `🔀 ${room.cpu === null ? "–" : `${Math.round(room.cpu)} %`}`)) : null;
    return h("div", {class: "queue-head-strip", role: "status", ...(card ? {"data-next": card.id} : {}), ...(line ? {"data-outside": ""} : {})},
      pause, ...next, line ? h("span", {class: "queue-outside"}, line) : null, gauge);
  }
