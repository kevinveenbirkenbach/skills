  /**
   * @param {Object} job a row of state.queue_jobs.
   * @returns {HTMLElement|null} what a running row waits for outside (474): how many jobs of the run or pull request are
   * green, run and are red, as a link to it in a new tab, how long ago the host counted them and, smaller, since when the
   * row waits; the row's own words, as text and without a link, for anything but an address on github.com; null for a
   * job that waits for nothing outside.
   */
  function queueAwaited(job) {
    const shown = QueueTab.awaited(job);
    if (!shown) {
      return null;
    }
    const what = shown.url ? h("a", {class: "link", href: shown.url, target: "_blank", rel: "noopener noreferrer", "aria-label": `${shown.words}, opens ${shown.url} in a new tab`}, shown.words) : document.createTextNode(shown.words);
    return h("span", {class: "queue-awaited"}, shown.url ? "GitHub: " : "Waits for ", what, shown.t === null ? null : h("span", {class: "muted queue-awaited-age"}, " · counted ", when(shown.t)),
      shown.since === null ? null : h("small", {class: "muted queue-awaited-clock"}, " · began to wait ", when(shown.since)));
  }

  const FATES = {
    none: {card: "", text: "It goes on"},
    docker: {card: "Ends with its session", text: "It ends with its session, because it uses Docker"},
    sandbox: {card: "Ends with its session", text: "It ends with its session, because the sandbox of the session ends with it"},
    session: {card: "", text: "It ends with the program that asked for it"},
  };

  /**
   * @param {Object} job a row of state.queue_jobs.
   * @returns {Object|null} what becomes of the job without its session (475), null for a row that does not say: {card,
   * text}, card the words its card carries, "" for a job that simply goes on, text the sentence of its sheet.
   */
  function fateOf(job) {
    if (job.alone) {
      return {card: "Session gone, goes on", text: "The session is gone and the job goes on. Cancel… ends it"};
    }
    return FATES[job.stays === null ? "none" : job.stays] || null;
  }

  /**
   * @param {Object} job a row of state.queue_jobs.
   * @returns {HTMLElement|null} before the reason on the card, what becomes of the job without its session (475), the
   * whole sentence as its tooltip; null for a job that simply goes on or does not say.
   */
  function queueFate(job) {
    const found = fateOf(job);
    return found && found.card ? h("span", {class: "queue-fate muted", "data-tip": found.text}, `${found.card} · `) : null;
  }

  /**
   * @param {Object} card a card of QueueTab.cards().
   * @param {Object} job its row of state.queue_jobs.
   * @param {number} waiting how many waiting cards the queue holds.
   * @returns {string} the tooltip of the job: the lines of QueueTab.tip() and the sentence of fateOf().
   */
  function queueTip(card, job, waiting) {
    const found = fateOf(job);
    return [...QueueTab.tip(card, job, nowSeconds(), waiting, queueTime), ...(found ? [found.text] : [])].map(revealed).join("\n");
  }

  /**
   * @param {Object} job a row of state.queue_jobs.
   * @returns {Array} the [term, value] rows of its sheet: those of QueueTab.details(), the place of its task in the register
   * (380) and the sentence of fateOf().
   */
  function queueDetails(job) {
    const found = fateOf(job);
    return [...QueueTab.details(job), ...(job.place ? [["Place", Placing.words(job.place)]] : []), ...(found ? [["Without its session", found.text]] : [])];
  }

  /**
   * @param {string} task an operator row's task.
   * @returns {Object|null} the running queue job of it that waits for something outside (474), null without one.
   */
  const awaitingJob = (task) => (state.queue_jobs || []).find((job) => job.task === task && QueueTab.awaited(job)) || null;

  /**
   * @param {string} task as awaitingJob() takes it.
   * @returns {Object|null} what the page shows of that job, which a signature holds instead of the job, whose free share
   * and run time change at every refresh; null without one.
   */
  const awaitedOf = (task) => (awaitingJob(task) ? QueueTab.awaited(awaitingJob(task)) : null);

  /**
   * @param {string} task as awaitingJob() takes it.
   * @returns {HTMLElement|null} queueAwaited() of that job for the list of the rows and the row's card, null without one.
   */
  const rowAwaited = (task) => (awaitingJob(task) ? h("span", {class: "row-awaited", "data-awaited": task}, queueAwaited(awaitingJob(task))) : null);

  /**
   * @returns {Array<HTMLElement>} what the Now view says about waiting: the programs outside the queue with the most
   * processor time as Resources › Machine names them (476), while a shown job waits for the processor; then the share
   * of jobs that waited over ten minutes before and since the lane for short jobs (454).
   */
  function queueWaits() {
    const busiest = QueueTab.waitsForCpu(shownQueueJobs()) && machineView.data ? MachinePanel.outsiders(machineView.data) : "";
    const late = QueueTab.late(queueTab.data);
    return [lateLines(), busiest ? h("p", {class: "muted queue-busiest", role: "status"}, busiest) : null, late ? h("p", {class: "muted queue-late"}, late) : null].filter((line) => line);
  }

  function drawQueueWaits() {
    queueTab.dom.waits.replaceChildren(...queueWaits());
    if (QueueTab.waitsForCpu(shownQueueJobs()) && Date.now() - machineView.at >= MACHINE_POLL) {
      machineView.at = Date.now();
      fetchMachine().then(() => queueTab.dom.waits.replaceChildren(...queueWaits()));
    }
  }
