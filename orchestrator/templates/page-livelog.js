  const JOB_CANCEL = "/api/jobs/cancel";
  const JOB_CANCEL_SIGN = "/api/jobs/cancel/sign";
  const LIVE_LOG_POLL = 2000;
  const LIVE_SKIPS = "a, button, input, textarea, select, summary, label, .match-file, .match-command-box";

  /**
   * @param {object} card a Match card.
   * @returns {Object|null} the hub job console of its row (the inbox item's job, its output masked by the hub), null
   * for a card without one.
   */
  function liveJob(card) {
    const item = card && !card.github ? state.inbox.find((entry) => keyOf(entry) === card.id) : null;
    return item && item.job ? item.job : null;
  }

  const textPicked = () => String(window.getSelection()).length > 0;

  /**
   * @param {object} card the front card, whose row has a hub job (liveJob()).
   * @param {MouseEvent} event the click on its body.
   * Flips the card to its live log (280, decision 5) and pauses an idle deck (holdDeck()); a click on a control, a
   * file or the command, or one that ends a text selection, leaves the card as it is.
   */
  function flipLive(card, event) {
    if ((event.target instanceof Element && event.target.closest(LIVE_SKIPS)) || textPicked()) {
      return;
    }
    matchView.flipped = card.id;
    holdDeck();
    drawMatch(true);
  }

  /**
   * @returns {boolean} whether a card showed its live log: a click on its back or Esc turns it to its front again, and
   * the pause stays until ▶.
   */
  function flipBack() {
    if (!matchView.flipped || !matchShown()) {
      return false;
    }
    matchView.flipped = "";
    drawMatch(true);
    return true;
  }

  /**
   * @param {object} card the front card.
   * @param {Object} job its liveJob().
   * @returns {HTMLElement} the card's back (280, decision 5): the last LiveLog.LINES lines of the job's output, its
   * status with how long it ran or its exit code, a link to the full log under its row in Waits on Operator and
   * ⏹ Cancel row, which only a passkey signature for exactly this job sends.
   */
  function liveBack(card, job) {
    const full = h("a", {class: "btn small ghost match-live-full", href: Nav.hashOf("inbox", null), ...named("Full log", "Full log: the job's console under its row in Waits on Operator")}, icon("bi-journal-text"), "Full log");
    const cancel = h("button", {type: "button", class: "btn small danger match-live-cancel", ...named("⏹ Cancel row", `Cancel row: one passkey signature stops ${revealed(card.title)}; without it nothing changes`), on: {click: () => cancelRow(card, job.id)}}, "⏹ Cancel row");
    const back = h("article", {class: "card match-card front match-live", "data-card": card.id, "data-job": job.id, "aria-label": `Live log of ${revealed(card.title)}`, on: {click: (event) => {
      if (!(event.target instanceof Element && event.target.closest("a, button")) && !textPicked()) {
        flipBack();
      }
    }}},
    h("header", {class: "match-head match-live-head"}, h("h2", {class: "match-title"}, icon("bi-terminal"), revealed(card.title)), h("p", {class: "match-live-status"})),
    h("div", {class: "match-body data-scroll"}, h("pre", {class: "match-live-log", role: "log", tabindex: "0", "aria-label": "Job output, last lines"}), h("div", {class: "actions match-live-actions"}, full, cancel)));
    paint(back, card.id);
    paintLive(back, job);
    return back;
  }

  /**
   * @param {HTMLElement} back a liveBack().
   * @param {Object} job its job as the hub serves it now.
   * Shows the job's last lines, plain text, following the end; its status; Cancel row only while it runs.
   */
  function paintLive(back, job) {
    const log = back.querySelector(".match-live-log");
    const text = LiveLog.lines(job.output, Ansi.parse).join("\n") || (jobOpen(job) ? "No output yet." : "No output.");
    if (log.textContent !== text) {
      log.textContent = text;
      log.scrollTop = log.scrollHeight;
    }
    back.dataset.status = job.status;
    back.querySelector(".match-live-status").replaceChildren(status(job.status), h("span", {}, consoleWords(job)));
    back.querySelector(".match-live-cancel").disabled = job.status !== "running";
  }

  function paintLiveLog() {
    const back = matchView.dom ? matchView.dom.stack.querySelector(".match-live") : null;
    const job = back ? liveJob({id: back.dataset.card}) : null;
    if (job && job.id === back.dataset.job) {
      paintLive(back, job);
    }
    followLive();
  }

  function followLive() {
    if (!matchView.flipped || !matchShown()) {
      window.clearTimeout(matchView.liveTimer);
      matchView.liveTimer = 0;
      return;
    }
    if (!matchView.liveTimer) {
      matchView.liveTimer = window.setTimeout(() => {
        matchView.liveTimer = 0;
        refresh();
        followLive();
      }, LIVE_LOG_POLL);
    }
  }

  /**
   * @param {object} card the card whose back showed the button.
   * @param {string} jobId its running job.
   * Sends the cancel only with a passkey signature for exactly that job; the runner then stops the job's process group
   * at its next beat and the row ends failed. A cancelled passkey sends nothing.
   */
  async function cancelRow(card, jobId) {
    const label = `Cancel row: ${card.title}`;
    const signed = await signedProof(JOB_CANCEL_SIGN, {id: jobId}, label, undefined, [SignItems.items.jobCancel(jobId)]);
    if (!signed) {
      return;
    }
    const result = await sendJson(JOB_CANCEL, {id: jobId, proof: signed.proof});
    toast(result.ok ? "Row cancelled" : "Row not cancelled", result.ok ? ["The runner stops it at its next beat; its row ends failed."] : fail(result), result.ok);
    if (result.ok) {
      refresh();
    }
  }
