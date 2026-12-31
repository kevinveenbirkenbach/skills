  function queueEdges(list) {
    const shown = QueueTab.edges(list.scrollLeft, list.clientWidth, list.scrollWidth);
    const row = list.closest(".queue-row");
    if (row) {
      row.classList.toggle("has-before", shown.before);
      row.classList.toggle("has-beyond", shown.beyond);
    }
  }

  function queueStep(list) {
    const card = list.querySelector(".queue-card");
    return card ? card.getBoundingClientRect().width + (parseFloat(getComputedStyle(list).columnGap) || 0) : list.clientWidth;
  }

  function queueScroll(list, way) {
    list.scrollBy({left: way * queueStep(list), behavior: calm.matches ? "auto" : "smooth"});
  }

  /**
   * @param {HTMLElement} list a .queue-cards row a re-render built.
   * Puts the row back where the operator left it, since a re-render builds a new one at its start.
   */
  function queueRestore(list) {
    if (list.isConnected) {
      list.scrollLeft = queueRow.left;
      queueEdges(list);
    }
  }

  const queueRestoreIn = (box) => box.querySelectorAll(".queue-cards").forEach(queueRestore);

  function queueHeld() {
    const sheet = document.getElementById("sheet");
    return {hover: queueRow.hover, focus: queueRow.focus, sheet: Boolean(sheet && !sheet.hidden), reduced: calm.matches};
  }

  function queueGlide() {
    window.clearTimeout(queueRow.timer);
    const every = QueueTab.glide(queueRow.carousel, {});
    if (every === null) {
      return;
    }
    if (QueueTab.glide(queueRow.carousel, queueHeld()) !== null) {
      document.querySelectorAll(".queue-row .queue-cards").forEach((list) => {
        list.scrollTo({left: QueueTab.nextLeft(list.scrollLeft, list.clientWidth, list.scrollWidth, queueStep(list)), behavior: "smooth"});
      });
    }
    queueRow.timer = window.setTimeout(queueGlide, every);
  }

  function pickCarousel(mode) {
    queueRow.carousel = QueueTab.carousel(mode);
    keep(QueueTab.CAROUSEL_KEY, queueRow.carousel);
    queueGlide();
  }

  /**
   * @returns {HTMLElement} the Row mode's ⋯ menu (240, 316): its speed "Off / Slow / Normal", saved per browser; built
   * once per queue view, its radios hold the pick themselves.
   */
  function queueMenu() {
    const choices = QueueTab.CAROUSEL.map(([id, label]) => h("label", {class: "queue-carousel-choice"}, h("input", {type: "radio", name: "queue-carousel", value: id, checked: queueRow.carousel === id,
      on: {change: () => pickCarousel(id)}}), label));
    return h("details", {class: "menu queue-menu"}, h("summary", {class: "btn small ghost icon-only", ...named("More", "More: the speed of the Row")}, icon("bi-three-dots")),
      h("div", {class: "menu-box end"}, h("fieldset", {class: "queue-carousel"}, h("legend", {}, "Row speed"), choices)));
  }

  /**
   * @param {Object[]} cards QueueTab.cards() of the shown jobs.
   * @param {Object[]} jobs the shown rows of state.queue_jobs.
   * @param {string} where "page" for the Queue tab, "home" for the Home widget: each keeps its own motion memo.
   * @returns {HTMLElement[]} the mini cards in grant order, an arriving one sliding in (300), and each card that left
   * less than QueueTab.MOTION_MS ago back at its old place, sliding out to the left while the row closes up.
   */
  function queueMoving(cards, jobs, where) {
    const waiting = cards.filter((card) => card.status === "waiting").length;
    const entries = cards.map((card) => ({id: card.id, card, job: jobs.find((job) => job.id === card.id)}));
    const moved = QueueTab.motion(queueRow.motion[where], entries, Date.now(), calm.matches);
    queueRow.motion[where] = moved.memo;
    const shown = entries.map((entry) => queueCard(entry.card, entry.job, waiting, {arrive: moved.arrive[entry.id]}));
    for (const gone of [...moved.leave].sort((a, b) => a.index - b.index)) {
      shown.splice(Math.min(gone.index, shown.length), 0, queueCard(gone.entry.card, gone.entry.job, waiting, {leave: gone.played}));
    }
    return shown;
  }

  /**
   * @returns {Object[]} the rows of state.queue_jobs the Queue page lists: those its own filter hides (queueJobShown())
   * and those of hidden agents stay out; the clock's centre counts them.
   */
  const listedQueueJobs = () => (state.queue_jobs || []).filter((job) => agentRowShown(job.session, job.agent) && queueJobShown(job));

  /**
   * @returns {Object[]} listedQueueJobs() the shared filter's Status and Kind let through (362), Row and Clock alike, read
   * as the Tasks views read a queue job (TaskQuery.jobRow()); nothing ticked lets every job through.
   */
  function shownQueueJobs() {
    const query = TaskQuery.parse(TaskQuery.appliedQuery(taskView.q, QUEUE_QUERY.keys));
    return listedQueueJobs().filter((job) => TaskQuery.matches(query, TaskQuery.jobRow(job), {held: () => QueueTab.held(job)}));
  }

  /**
   * @returns {string} why the strip shows no job: the queue gave the hub no answer, the filter or a quiet agent hides
   * every job, or the queue is empty.
   */
  function queueNoneText() {
    if (state.queue_jobs === null) {
      return "The queue gave no answer; jobs may still wait. This page asks again by itself.";
    }
    const hidden = (state.queue_jobs || []).length;
    return hidden ? `No job shows here: the filter or quiet agents hide ${hidden}` : "Nothing waits";
  }

  /**
   * @returns {HTMLElement|null} how old the shown list is while the queue gives the hub no newer one, null for a list of now.
   */
  function queueKept() {
    if (!state.queue_kept) {
      return null;
    }
    const minutes = Math.max(1, Math.round((nowSeconds() - state.queue_kept) / 60));
    return h("p", {class: "muted queue-kept", role: "status"}, icon("bi-clock-history"),
      `This list is of ${clock.format(state.queue_kept * 1000)}, ${minutes} min ago: the queue gives no newer one. The hub asks again every few seconds.`);
  }

  /**
   * @param {boolean} [home] whether the strip is the Home widget's (299, decision 2): then only the cards and the pause
   * mark of 322, without the head strip and the batch bar. Without a card it shows
   * queueNoneText().
   * @returns {HTMLElement} the strip of the Now sub-tab, marked as the pin area QueueTab.AREAS.strip with its card row
   * as QueueTab.AREAS.cards (301), so the context menu pins either; the jobs the one filter hides (queueJobShown()) and
   * those of hidden agents stay out.
   */
  function queueNow(home) {
    const jobs = shownQueueJobs();
    const cards = QueueTab.cards(jobs);
    const drawn = queueMoving(cards, jobs, home ? "home" : "page");
    if (!drawn.length) {
      return h("div", {class: "stack", "data-area": QueueTab.AREAS.strip}, home ? queuePauseBadge() : null, home ? queueKept() : null, h("p", {class: "muted queue-none", "data-area": QueueTab.AREAS.cards}, queueNoneText()));
    }
    const list = h("ul", {class: "queue-cards", "aria-label": "Running and waiting jobs in grant order", on: {
      scroll: (event) => {
        queueRow.left = event.currentTarget.scrollLeft;
        queueEdges(event.currentTarget);
      },
      wheel: (event) => {
        const row = event.currentTarget;
        const shown = QueueTab.edges(row.scrollLeft, row.clientWidth, row.scrollWidth);
        if (!event.ctrlKey && Math.abs(event.deltaY) > Math.abs(event.deltaX) && (event.deltaY > 0 ? shown.beyond : shown.before)) {
          event.preventDefault();
          row.scrollBy({left: event.deltaY});
        }
      },
      pointerenter: () => {
        queueRow.hover = true;
      },
      pointerleave: () => {
        queueRow.hover = false;
      },
      focusin: () => {
        queueRow.focus = true;
      },
      focusout: () => {
        queueRow.focus = false;
      },
    }}, drawn);
    const way =(step, glyph, label) => h("button", {type: "button", class: `btn small ghost icon-only queue-step ${step < 0 ? "is-before" : "is-beyond"}`, ...named(label), on: {click: () => queueScroll(list, step)}}, icon(glyph));
    window.requestAnimationFrame(() => queueRestore(list));
    const lane = h("div", {class: "queue-row queue-lane", "data-area": QueueTab.AREAS.cards}, way(-1, "bi-chevron-left", "Earlier cards ‹"), list, way(1, "bi-chevron-right", "Later cards ›"));
    return h("div", {class: "queue-now-row stack", "data-area": QueueTab.AREAS.strip}, home ? queueKept() : null, ...(home ? [queuePauseBadge()] : [queueHeadStrip(QueueTab.next(cards), jobs), queueBatchBar(jobs)]), lane);
  }
