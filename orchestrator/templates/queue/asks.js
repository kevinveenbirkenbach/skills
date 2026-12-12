  const START_NOW = {label: "Start now", asked: "Start asked"};
  const SKIP_QUEUE = {label: "Skip queue", asked: "Skip asked"};

  /**
   * @param {string} id a queue job id.
   * @returns {string|null} QueueTab.askState() of its Start now against the current state.queue_jobs.
   */
  function askedOf(id) {
    return QueueTab.askState(queueTab.asked[id] || null, (state.queue_jobs || []).find((job) => job.id === id) || null, Date.now());
  }

  /**
   * @param {HTMLElement} button a Start now button.
   * @param {string} words what it reads while asked.
   * Turns it into the asked look (249, decision 2) at once: disabled, outlined, a spinner and words with an ellipsis.
   */
  function showAsked(button, words) {
    button.disabled = true;
    button.setAttribute("data-asked", "");
    button.replaceChildren(h("span", {class: "queue-spin", "aria-hidden": "true"}), `${words}…`);
  }

  function settleAsked() {
    for (const id of Object.keys(queueTab.asked)) {
      const found = askedOf(id);
      if (found === "expired") {
        toast(`Start now ${id}: no override after ${QueueTab.ASK_TIMEOUT_MS / 1000} s`, [QueueTab.askCause(queueTab.asked[id], state.jobs, state.runner_down)], false);
      }
      if (found !== "asked") {
        delete queueTab.asked[id];
      }
    }
    window.clearTimeout(queueTab.askTimer);
    if (Object.keys(queueTab.asked).length) {
      queueTab.askTimer = window.setTimeout(async () => {
        await load();
        settleAsked();
      }, QueueTab.ASK_POLL_MS);
    }
  }

  /**
   * @param {string[]} argv `override <id>... --mode absolute|flexible` (QueueTab.startArgv()).
   * @param {string} label what the passkey prompt and the toast name.
   * @param {function(): void} asked runs right after the passkey, so the pressed button takes the asked look at once.
   * @returns {Promise<boolean>} whether the hub handed the override to the runner; right after the passkey every id
   * counts as asked (249, decision 2) until the state shows it, it starts or settleAsked() times it out. A canceled
   * passkey sends nothing and proofFor() toasts why; the jobs repaint once the hub answered (repaintQueue()).
   */
  async function askOverride(argv, label, asked) {
    const signed = await proveQueue([argv], label);
    if (signed === null) {
      return false;
    }
    const ids = QueueTab.startIds(argv);
    for (const id of ids) {
      queueTab.asked[id] = QueueTab.ask(Date.now());
    }
    asked();
    repaintQueue();
    const result = await sendQueue(signed, label);
    for (const id of ids.filter((one) => queueTab.asked[one])) {
      if (result.ok) {
        queueTab.asked[id].jobs = result.data.jobs;
      } else {
        delete queueTab.asked[id];
      }
    }
    repaintQueue();
    return result.ok;
  }

  /**
   * @param {string} verb one of QueueTab.ACTIONS' verbs.
   * @param {string[]} ids the jobs its button names.
   * @param {string} label what the toast names.
   * @returns {boolean} whether the button has nothing to send (QueueTab.actRefusal()): the toast then says why, the
   * jobs repaint and no passkey opens.
   */
  function actRefused(verb, ids, label) {
    const why = QueueTab.actRefusal(verb, ids, state.queue_jobs);
    if (why) {
      toast(`${label}: not sent`, [why], false);
      repaintQueue();
    }
    return Boolean(why);
  }

  /**
   * @param {string[]} ids the waiting jobs the arrow starts.
   * @param {Object} words {label, asked} of the main part.
   * @param {boolean} signed whether the override is signed already: the menu item then looks disabled and its click
   * only toasts why (actRefused()).
   * @param {function(string): Promise<void>} start signs the override in the mode given.
   * @returns {HTMLElement} the arrow on the right of a Start now (285, decision 5): its menu holds "<label>, absolute".
   */
  function startArrow(ids, words, signed, start) {
    const name = ids.join(" ");
    const item = h("button", {type: "button", class: "menu-item queue-start-absolute", role: "menuitem", "data-start-absolute": name, ...(signed ? {"aria-disabled": "true"} : {}),
      ...named(`${words.label}, absolute: ${name}`, `${words.label}, absolute: every other job but a light one waits behind ${name} for its whole run`), on: {click: async (event) => {
        event.stopPropagation();
        const menu = event.currentTarget.closest("details");
        if (menu) {
          menu.open = false;
        }
        await start("absolute");
      }}}, icon("bi-lock"), `${words.label}, absolute`);
    return h("details", {class: "menu queue-start-more"}, h("summary", {class: "btn small primary icon-only queue-start-arrow", "data-start-more": name, ...named(`More ways to start ${name}`, `${words.label}: the main part starts flexible; this arrow starts absolute`),
      on: {click: (event) => event.stopPropagation()}}, icon("bi-caret-down-fill")), h("div", {class: "menu-box end"}, item));
  }

  /**
   * @param {Object} job a waiting row of state.queue_jobs.
   * @param {Object} words {label, asked}: the button's words before and after the override is signed, START_NOW on the
   * queue cards and SKIP_QUEUE for the same override in the queue head list of Resources.
   * @returns {HTMLElement} the split button (285, decision 5): its main part signs `queue.py override <id> --mode
   * flexible` with one passkey, its arrow (startArrow()) the same with `--mode absolute`; the job then starts past the
   * band while the live guard allows; a canceled passkey sends nothing. Right after the passkey the main part reads
   * `<asked>…` with a spinner until the override shows (249). A job already signed or no longer waiting sends nothing
   * and toasts why (actRefused()).
   */
  function startNow(job, words) {
    const hint = job.override ? `${job.id}: ${words.label} is signed; it starts once the live guard and the disk allow` : `${words.label}: ${job.id} starts flexible and skips the band, slots, reservations and rank; the live guard and the disk still hold it`;
    const start = async (mode) => {
      const label = `${words.label}${mode === "absolute" ? ", absolute" : ""} ${job.id}`;
      if (!actRefused("override", [job.id], label) && await askOverride(QueueTab.startArgv([job.id], mode), label, () => showAsked(button, words.asked))) {
        await load();
      }
    };
    const button = h("button", {type: "button", class: "btn small primary queue-start", "data-start": job.id, ...(job.override ? {"aria-disabled": "true"} : {}), ...named(`${words.label}: ${job.id}`, hint), on: {click: async (event) => {
      event.stopPropagation();
      await start("flexible");
    }}}, icon("bi-lightning-charge"), job.override ? words.asked : words.label);
    if (askedOf(job.id) === "asked") {
      showAsked(button, words.asked);
    }
    return h("span", {class: "queue-split", "data-split": job.id}, button, startArrow([job.id], words, job.override, start));
  }
