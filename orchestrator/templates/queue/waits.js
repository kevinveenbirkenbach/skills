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
    return [busiest ? h("p", {class: "muted queue-busiest", role: "status"}, busiest) : null, late ? h("p", {class: "muted queue-late"}, late) : null].filter((line) => line);
  }

  function drawQueueWaits() {
    queueTab.dom.waits.replaceChildren(...queueWaits());
    if (QueueTab.waitsForCpu(shownQueueJobs()) && Date.now() - machineView.at >= MACHINE_POLL) {
      machineView.at = Date.now();
      fetchMachine().then(() => queueTab.dom.waits.replaceChildren(...queueWaits()));
    }
  }
