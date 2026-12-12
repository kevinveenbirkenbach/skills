  const JOB_LOG_POLL = 1000;
  const JOB_LOG_LINES = 2000;
  const JOB_LOG_GHOSTS = 12;
  const jobLog = {token: null, job: null, offset: -1, timer: 0, paused: false, style: null, dom: null};

  /**
   * @param row - a task row of the task sheet.
   * @returns {string} the register task whose queue jobs the sheet lists: the parent task of a queue row.
   */
  const jobLogTask = (row) => (row.queue ? row.queue.parent : row.task);

  /**
   * @returns {HTMLElement[]} grey stand-in lines the blurred terminal shows before the approval; no log byte.
   */
  const jobLogGhosts = () => Array.from({length: JOB_LOG_GHOSTS}, (_, index) => h("div", {class: "joblog-line joblog-ghost"}, "•".repeat(18 + ((index * 11) % 40))));

  /**
   * @param job - a job of POST /api/queue/logs.
   * @returns {string} its result as the terminal head shows it.
   */
  const jobLogResult = (job) => (job.status === "running" ? "running" : job.exit === null ? "ended" : `exit ${job.exit}`);

  /**
   * @param row - the task row the sheet shows.
   * @returns {HTMLElement} the Queue jobs section: the task's running and recently finished queue jobs, loaded at
   * once, and the slot the picked job's terminal opens in.
   */
  function jobLogSection(row) {
    const list = h("div", {class: "chips joblog-jobs", role: "group", "aria-label": "Queue jobs"}, h("p", {class: "muted"}, "Loading the queue jobs …"));
    const host = h("div", {class: "joblog-host"});
    loadJobLogJobs(jobLogTask(row), list, host);
    return h("section", {class: "joblog", "data-task": row.task}, h("h3", {}, "Queue jobs"), list, host);
  }

  async function loadJobLogJobs(task, list, host) {
    const result = await sendJson("/api/queue/logs", {task});
    if (!result.ok || !result.data) {
      list.replaceChildren(h("p", {class: "muted"}, `Queue jobs: ${fail(result).join(" ")}`));
      return;
    }
    const jobs = result.data.jobs;
    list.replaceChildren(...(jobs.length ? jobs.map((job) => jobLogChip(job, list, host)) : [h("p", {class: "muted"}, "No running or recent queue job of this task.")]));
  }

  function jobLogChip(job, list, host) {
    const words = `${job.kind} · ${job.cmd}`;
    const hint = job.status === "running" ? `Show the output of the running job ${job.job}` : `Show the last 500 lines of ${job.job}, ${jobLogResult(job)}`;
    return h("button", {type: "button", class: "chip joblog-pick", "data-job": job.job, "data-status": job.status, "aria-pressed": "false", ...named(revealed(words), revealed(hint)), on: {click: () => pickJobLog(job, list, host)}},
      pill(jobLogResult(job), job.status === "running" ? "ok" : job.exit === 0 ? "neutral" : "bad"), h("span", {class: "joblog-word"}, revealed(words)));
  }

  /**
   * @param job - the picked job.
   * @param list - the job chips.
   * @param host - the slot of the terminal.
   * Ends any earlier approval, then shows a blurred terminal of stand-in lines with its Unblur with passkey button.
   */
  function pickJobLog(job, list, host) {
    endJobLog();
    [...list.querySelectorAll(".joblog-pick")].forEach((chip) => chip.setAttribute("aria-pressed", String(chip.dataset.job === job.job)));
    const lines = h("div", {class: "joblog-lines", role: "log", tabindex: "0", "aria-label": `Output of ${job.job}`}, ...jobLogGhosts());
    const unblur = h("button", {type: "button", class: "btn small joblog-unblur", ...named("Unblur with passkey", `Unblur with passkey: your passkey approves reading ${job.job} until this popup closes; no line reaches the page before`), on: {click: () => unblurJobLog(job)}}, icon("bi-key"), "Unblur with passkey");
    const pause = h("button", {type: "button", class: "btn small ghost joblog-pause", "aria-pressed": "false", ...named("Pause", "Pause: new lines keep arriving, the view stops scrolling"), on: {click: () => pauseJobLog(!jobLog.paused)}}, icon("bi-pause-fill"), "Pause");
    const jump = h("button", {type: "button", class: "btn small ghost joblog-jump", ...named("Jump to end", "Jump to end: scroll to the newest line and follow it again"), on: {click: () => pauseJobLog(false)}}, icon("bi-arrow-down-circle"), "Jump to end");
    const result = h("span", {class: "joblog-result muted"}, jobLogResult(job));
    const term = h("div", {class: "joblog-term blurred", "data-job": job.job},
      h("div", {class: "joblog-bar"}, h("code", {}, revealed(job.job)), result, h("span", {class: "spacer"}), pause, jump),
      h("div", {class: "joblog-screen"}, lines, h("div", {class: "joblog-veil"}, unblur)));
    host.replaceChildren(term);
    Object.assign(jobLog, {job: job.job, offset: -1, paused: false, style: null, dom: {term, lines, pause, result}});
  }

  function pauseJobLog(paused) {
    jobLog.paused = paused;
    if (!jobLog.dom) {
      return;
    }
    jobLog.dom.pause.setAttribute("aria-pressed", String(paused));
    if (!paused) {
      jobLog.dom.lines.scrollTop = jobLog.dom.lines.scrollHeight;
    }
  }

  async function unblurJobLog(job) {
    const label = `Unblur job log: ${job.job}`;
    const signed = await signedProof("/api/queue/log/sign", {job: job.job}, label, null, [SignItems.items.joblog(job.job)]);
    const shown = () => jobLog.job === job.job && jobLog.dom && jobLog.dom.term.isConnected;
    if (!signed || !signed.proof || !shown()) {
      return;
    }
    const opened = await sendJson("/api/queue/log/open", {job: job.job, proof: signed.proof});
    if (!opened.ok || !opened.data) {
      toast(`${label}: not possible`, fail(opened), false);
      return;
    }
    if (!shown()) {
      sendJson("/api/queue/log/close", {token: opened.data.token});
      return;
    }
    jobLog.token = opened.data.token;
    jobLog.dom.term.classList.remove("blurred");
    readJobLog();
  }

  async function readJobLog() {
    jobLog.timer = 0;
    const {token, dom} = jobLog;
    if (!token) {
      return;
    }
    if (!dom.term.isConnected) {
      endJobLog();
      return;
    }
    const result = await sendJson("/api/queue/log/read", {token, offset: jobLog.offset});
    if (jobLog.token !== token) {
      return;
    }
    if (!result.ok || !result.data) {
      blurJobLog(fail(result));
      return;
    }
    showJobLog(result.data);
    if (!result.data.done) {
      jobLog.timer = window.setTimeout(readJobLog, JOB_LOG_POLL);
    }
  }

  /**
   * @param data - one answer of POST /api/queue/log/read: {text, offset, reset, truncated, done, exit}.
   * Appends its lines with their ANSI colours as classes, the whole view replaced on the first read or a reset,
   * led by a marker line once the log dropped lines since the last read (truncated), keeping the last JOB_LOG_LINES
   * lines, then follows the end unless paused.
   */
  function showJobLog(data) {
    const dom = jobLog.dom;
    const fresh = jobLog.offset < 0 || data.reset;
    const parsed = Ansi.parse(data.text, fresh ? null : jobLog.style);
    jobLog.style = parsed.style;
    const marker = data.truncated ? [h("div", {class: "joblog-line joblog-truncated muted", role: "note"}, "[truncated: the log kept only its newest part; lines between the last read and here are gone]")] : [];
    const nodes = [...marker, ...parsed.lines.map((spans) => h("div", {class: "joblog-line"}, ...spans.map((span) => (span.cls ? h("span", {class: span.cls}, span.text) : span.text))))];
    const count = (fresh ? 0 : dom.lines.children.length) + nodes.length;
    if (fresh || count > JOB_LOG_LINES) {
      dom.lines.replaceChildren(...[...(fresh ? [] : dom.lines.children), ...nodes].slice(-JOB_LOG_LINES));
    } else {
      dom.lines.append(...nodes);
    }
    jobLog.offset = data.offset;
    dom.result.textContent = data.done ? jobLogResult({status: "finished", exit: data.exit}) : "running";
    if (!jobLog.paused) {
      dom.lines.scrollTop = dom.lines.scrollHeight;
    }
  }

  function blurJobLog(lines) {
    const {job, dom} = jobLog;
    endJobLog();
    if (dom && dom.term.isConnected) {
      Object.assign(jobLog, {job, dom});
      dom.term.classList.add("blurred");
      dom.lines.replaceChildren(...jobLogGhosts());
      toast("Job log blurred again", lines, false);
    }
  }

  /**
   * Ends the approval: stops the polling, tells the hub to drop the grant and forgets the token; the sheet calls it
   * whenever it closes or opens anew, and a poll that finds its terminal gone calls it too.
   */
  function endJobLog() {
    if (jobLog.timer) {
      window.clearTimeout(jobLog.timer);
    }
    if (jobLog.token) {
      sendJson("/api/queue/log/close", {token: jobLog.token});
    }
    Object.assign(jobLog, {token: null, job: null, offset: -1, timer: 0, paused: false, style: null, dom: null});
  }
