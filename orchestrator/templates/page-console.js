  const consoles = new Map();
  const FOLLOW_SLACK = 12;
  const CONSOLE_POLL = 2000;
  const jobOpen = (job) => job.status === "queued" || job.status === "running";
  const withoutOutput = (item) => (item.job ? {...item, job: {...item.job, output: null}} : item);
  const consoleSizes = new ResizeObserver((entries) => {
    for (const entry of entries) {
      const view = consoles.get(entry.target.dataset.job);
      if (view && view.follow) {
        view.out.scrollTop = view.out.scrollHeight;
      }
    }
  });

  function lasting(seconds) {
    const total = Math.max(0, Math.round(seconds));
    if (total < 60) {
      return `${total} s`;
    }
    if (total < 3600) {
      return `${Math.floor(total / 60)} min ${total % 60} s`;
    }
    return `${Math.floor(total / 3600)} h ${Math.floor((total % 3600) / 60)} min`;
  }

  function consoleWords(job) {
    if (job.status === "queued") {
      return `waiting for the runner for ${lasting(nowSeconds() - job.created_ts)}`;
    }
    if (job.status === "running") {
      return `running for ${lasting(nowSeconds() - job.started)}`;
    }
    if (job.status === "refused") {
      return "it did not start, the reason stands below";
    }
    return `Exit code ${job.code} after ${lasting(job.finished - job.started)}`;
  }

  /**
   * @param {Object} view a console: keeps how far it is scrolled and whether it follows its end. A box outside the page
   * always reads 0, which is no place anybody scrolled to.
   */
  function noteScroll(view) {
    const {out} = view;
    if (out.clientHeight) {
      view.top = out.scrollTop;
      view.follow = out.scrollHeight - out.scrollTop - out.clientHeight <= FOLLOW_SLACK;
    }
  }

  function paintConsole(view, job) {
    if (view.out.scrollTop && view.out.scrollTop !== view.top) {
      noteScroll(view);
    }
    const text = job.output || (jobOpen(job) ? "No output yet." : "No output.");
    if (view.out.textContent !== text) {
      showText(view.out, text);
    }
    view.box.dataset.status = job.status;
    view.box.classList.toggle("is-working", job.status === "running");
    view.line.replaceChildren(status(job.status), h("span", {}, consoleWords(job)));
  }

  function consoleOf(job) {
    let view = consoles.get(job.id);
    if (!view) {
      const out = h("pre", {class: "console-out", tabindex: "0", "aria-label": "Command output", "data-job": job.id});
      const line = h("div", {class: "console-status"});
      view = {box: h("div", {class: "console", "data-job": job.id}, line, out), out, line, follow: true, top: 0};
      out.addEventListener("scroll", () => noteScroll(view));
      consoles.set(job.id, view);
      consoleSizes.observe(out);
    }
    paintConsole(view, job);
    return view.box;
  }

  function settleConsoles(items) {
    const shown = new Set(items.filter((item) => item.job).map((item) => item.job.id));
    for (const [id, view] of consoles) {
      if (!shown.has(id)) {
        consoleSizes.unobserve(view.out);
        consoles.delete(id);
      } else if (view.box.isConnected) {
        view.out.scrollTop = view.follow ? view.out.scrollHeight : view.top;
      }
    }
  }

  function repaintConsoles(items) {
    for (const item of items) {
      const view = item.job ? consoles.get(item.job.id) : null;
      if (view) {
        paintConsole(view, item.job);
      }
    }
    settleConsoles(items);
  }

  async function dismissJob(job) {
    const result = await sendJson("/api/inbox/dismiss", {id: job.id});
    if (!result.ok && !closeGone(result, state.inbox.filter((item) => item.job && item.job.id === job.id).map(keyOf), "Close")) {
      toast("Cannot close", fail(result), false);
    }
    await load();
  }

  /**
   * @returns {boolean} whether a console the page shows belongs to a running job that has output.
   */
  const liveOutputShown = () => state.inbox.some((item) => item.job && item.job.status === "running" && Boolean(item.job.output) && consoles.has(item.job.id) && consoles.get(item.job.id).box.isConnected);

  window.setInterval(() => {
    const waits = ui.screen === "inbox" && state.inbox.some((item) => item.held || (item.job && jobOpen(item.job)));
    if (waits || (ui.screen === "stream" && liveOutputShown())) {
      refresh();
    }
  }, CONSOLE_POLL);
