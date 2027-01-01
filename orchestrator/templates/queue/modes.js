  /**
   * @param {string} id a mode of QueueClock.MODES the queue view draws itself, Row or Clock.
   * Keeps it per browser and draws the Now sub-tab in it; a new dial places its cards without motion.
   */
  function pickQueueMode(id) {
    queueTab.mode = QueueClock.mode(id);
    keep(QueueClock.KEY, queueTab.mode);
    queueTab.dial = null;
    drawQueue();
  }

  /**
   * @returns {HTMLElement} the mode switch of the Now sub-tab (316), built once per queue view: Row and Clock as icons
   * whose aria-pressed drawQueueTabs() sets, Harbour as a link to its crane queue view (317, decision 21), each with its
   * tooltip.
   */
  function queueModes() {
    const entry = (spec) => (spec.screen ? h("a", {href: Nav.hashOf(spec.screen, Nav.HARBOUR_QUEUE), "data-mode": spec.id, ...named(spec.label, spec.hint)}, icon(spec.icon))
      : h("button", {type: "button", class: "icon-only", "data-mode": spec.id, "aria-pressed": String(queueTab.mode === spec.id), ...named(spec.label, spec.hint), on: {click: () => pickQueueMode(spec.id)}}, icon(spec.icon)));
    return h("div", {class: "segmented queue-modes", role: "group", ...named("Queue mode")}, QueueClock.MODES.map(entry));
  }

  /**
   * @param {string} key a QueueClock.SHOWS key, a status of the shared filter.
   * @returns {boolean} whether the shared filter's Status shows its jobs (362): the switch's aria-pressed.
   */
  const queueShown = (key) => TaskQuery.statusShows(TaskQuery.statusTicks(taskView.q), key);

  /**
   * @returns {HTMLElement} the group switches of the Clock mode (361), built once per queue view: Running and Waiting,
   * each with the icon of its centre count, as toggles whose aria-pressed drawQueueTabs() sets, each with its tooltip; a
   * switch is the Status box of its name in the one filter (362), a click ticks or unticks it there.
   */
  function queueShows() {
    return h("div", {class: "segmented queue-shows", role: "group", ...named("Shown jobs")}, QueueClock.SHOWS.map((spec) => h("button", {type: "button", "data-show": spec.key,
      "aria-pressed": String(queueShown(spec.key)), ...named(spec.label, spec.hint), on: {click: () => tickStatus(spec.key, !queueShown(spec.key))}}, icon(spec.icon), spec.label)));
  }

  /**
   * @param {Object} card a card of QueueTab.cards().
   * @param {Object} job its row of state.queue_jobs.
   * @param {number} waiting how many waiting cards the queue holds.
   * @returns {HTMLElement} the card of a dial item (316): the agent's face and the headline on one line, queueTip()
   * as its tooltip; a click or Enter outside the face opens the job's sheet as the shown jobs hold it then, since
   * QueueClock.paint() keeps a card whose content stays.
   */
  function dialCard(card, job, waiting) {
    const tip = queueTip(card, job, waiting);
    const open = () => openQueueJob(card.id, shownQueueJobs());
    return h("div", {class: "queue-clock-card", "data-job": card.id, tabindex: "0", "aria-haspopup": "dialog", ...named(revealed(card.headline), tip), on: {
      click: (event) => !event.target.closest("button, a") && open(),
      keydown: (event) => event.key === "Enter" && event.target === event.currentTarget && open()}},
    agentFace(card.agent), h("strong", {class: "queue-headline"}, revealed(card.headline)));
  }

  /**
   * @param {HTMLElement} box the centre of the dial, a live region built once with the dial.
   * @param {Object[]} cards QueueTab.cards() of the shown jobs.
   * @param {Object[]} jobs the shown rows of state.queue_jobs.
   * @param {string} none queueNoneText() while the ring holds no job, "" otherwise: it stands where the headline does,
   * and the counts of no job at all stay out.
   * Writes the centre (316) into box only when it changed, so the live region speaks a change and only then: today's
   * p50 flow time of the queue jobs large with wait | work below it (FlowTime.centre() of state.flow_today, 333), the
   * running job's headline on one line, the load and the counts of running, waiting and held jobs as symbols with their
   * tooltips, led by the pause mark while the queue is paused (322).
   */
  function fillCentre(box, cards, jobs, none) {
    const found = QueueClock.centre(cards, jobs);
    const flow = FlowTime.centre(state.flow_today);
    const load = found.load === null ? "–" : `${found.load} %`;
    const title = found.title ? revealed(found.title) : "Nothing runs";
    const flowParts = flow ? [h("strong", {class: "queue-clock-flow", "data-flow": "p50", role: "img", ...named(`p50 ${flow.p50}`, `Today's median flow time of ${flow.n} finished queue jobs, enqueue to end`)}, flow.p50),
      h("span", {class: "queue-clock-split", "data-flow": "split"}, flow.split)] : [];
    const headline = none ? h("p", {class: "muted queue-none"}, none) : h("strong", {class: "queue-headline queue-clock-title", title}, found.title ? title : "–");
    const counts = [h("span", {class: "queue-clock-load", "data-load": found.load ?? "", role: "img", ...named(`Load ${load}`, `Load: the host's busy CPU, ${load}`)}, icon("bi-speedometer2"), load),
      h("span", {class: "queue-clock-counts"}, QueueClock.COUNTS.map((spec) => h("span", {class: "queue-clock-count", "data-count": spec.key, role: "img",
        ...named(`${spec.label}: ${found.counts[spec.key]}`)}, icon(spec.icon), String(found.counts[spec.key]))))];
    const parts = [queuePauseBadge(), ...flowParts, headline, ...(jobs.length ? counts : [])];
    if (box.innerHTML !== h("div", {}, ...parts).innerHTML) {
      box.replaceChildren(...parts.filter(Boolean));
    }
  }

  /**
   * @param {HTMLElement} arc the dial's arc around its centre.
   * @param {Object|undefined} job the first running row of state.queue_jobs.
   * Draws QueueClock.arc() (316) of job through --arc and --arc-colour, its tone as data-arc; "" hides it.
   */
  function fillArc(arc, job) {
    const shown = QueueClock.arc(job, nowSeconds());
    arc.dataset.arc = shown ? shown.tone : "";
    arc.style.setProperty("--arc", shown ? String(shown.percent) : "0");
    arc.style.setProperty("--arc-colour", shown ? shown.colour : "transparent");
  }

  /**
   * @param {Object} attrs further attributes of its box, such as the page's data-panel, by which the context menu pins
   * the dial alone; a Home tile passes none.
   * @returns {Object} {ring, centre, arc, box} of a new dial.
   */
  function newDial(attrs) {
    const ring = h("ol", {class: "queue-clock-ring", "aria-label": "Queue jobs: the waiting ones in grant order from 12 o'clock, the running ones before it"});
    const centre = h("div", {class: "queue-clock-centre", role: "status", "aria-label": "Running job, load and counts"});
    const arc = h("span", {class: "queue-clock-arc", "aria-hidden": "true"});
    return {ring, centre, arc, box: h("div", {class: "queue-clock", ...attrs}, h("span", {class: "queue-clock-noon", "aria-hidden": "true"}), arc, ring, h("div", {class: "queue-clock-hub"}, centre))};
  }

  /**
   * @param {Object} dial newDial()'s, kept between draws by its owner: the queue page or the Home tile.
   * @returns {HTMLElement} the Clock mode (316) drawn into it: the jobs of the picked
   * statuses and kinds (362) share its ring by slot (361), the waiting ones clockwise from 12 o'clock, the running ones
   * before it, as cards, above QueueClock.DOTS_ABOVE as dots whose card shows on hover and focus; its centre is
   * fillCentre()'s over every listed job. QueueClock.paint() moves the cards.
   */
  function queueDial(dial) {
    const jobs = shownQueueJobs();
    const listed = listedQueueJobs();
    const cards = QueueTab.cards(jobs);
    const waiting = cards.filter((card) => card.status === "waiting").length;
    const byId = new Map(jobs.map((job) => [job.id, job]));
    QueueClock.paint(dial.ring, QueueClock.layout(cards, jobs, nowSeconds()), {calm: calm.matches, make: (entry) => dialCard(entry.card, byId.get(entry.id), waiting)});
    fillCentre(dial.centre, QueueTab.cards(listed), listed, jobs.length ? "" : queueNoneText());
    fillArc(dial.arc, listed.find((job) => job.status === "active"));
    return dial.box;
  }

  function drawQueueNow() {
    const dom = queueTab.dom;
    const kept = queueKept();
    dom.kept.hidden = kept === null;
    dom.kept.replaceChildren(...(kept ? [kept] : []));
    drawReviewGroup(dom.reviews);
    if (queueTab.mode !== "clock" || state.queue_jobs === null) {
      fadeSwap(dom.jobs, [queueNow()]).then(() => queueRestoreIn(dom.jobs));
      return;
    }
    queueTab.dial ||= newDial({"data-panel": CLOCK_PANEL});
    const dial = queueDial(queueTab.dial);
    if (dom.jobs.firstElementChild !== dial || dom.jobs.childElementCount !== 1) {
      fadeSwap(dom.jobs, [dial]);
    }
  }
