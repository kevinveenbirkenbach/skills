  const CLOCK_PANEL = "stream/queue-clock";

  /**
   * @returns {HTMLElement} the Home widget of the clock alone, with a dial of its own beside the queue page's;
   * queueNoneText() before the first answer of the queue.
   */
  function homeQueueClock() {
    homeFetch("queue", fetchQueue);
    queueTab.clockDial ||= newDial({});
    queueTab.clockTile ||= h("div", {class: "queue-clock-tile"}, queueTab.clockDial.box);
    if (state.queue_jobs === null) {
      return h("p", {class: "muted queue-none"}, queueNoneText());
    }
    queueDial(queueTab.clockDial);
    const kept = queueKept();
    queueTab.clockTile.replaceChildren(...(kept ? [kept] : []), queueTab.clockDial.box);
    return queueTab.clockTile;
  }

  Panels.panel(CLOCK_PANEL, "Tasks: queue clock", `#tasks/queue?open=${Panels.PANEL}:${CLOCK_PANEL}`, homeQueueClock, "", [4, 5], "li.queue-clock-item[data-job]:not(.is-leaving)");

  /**
   * @param {string} id a panel id its page does not show.
   * @returns {null} for the caller to look again: the queue page of an opened clock turns to its Now tab and
   * its Clock mode first.
   */
  function showQueueClock(id) {
    if (id === CLOCK_PANEL && queueTab.sub !== "now") {
      pickQueueSub("now");
    }
    if (id === CLOCK_PANEL && queueTab.mode !== "clock") {
      pickQueueMode("clock");
    }
    return null;
  }
