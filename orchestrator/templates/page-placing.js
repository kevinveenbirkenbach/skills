  const placingPage = {order: null, notice: null, seen: ""};

  /**
   * @param {Object[]} jobs the jobs of Placing.late().
   * @returns {HTMLElement} the first ones with their wait, what holds them and Jump, which the passkey signs.
   */
  function lateList(jobs) {
    const more = jobs.length - Placing.SHOWN;
    const {icon: glyph, hint} = QueueTab.ACTIONS.find((action) => action.verb === "jump");
    const jump = (id) => h("button", {type: "button", class: "btn small accept", ...named(`Jump: ${id}`, hint), on: {click: () => queueAct("jump", [id], false, "flexible")}}, icon(glyph), "Jump");
    return h("ul", {class: "late-jobs"}, jobs.slice(0, Placing.SHOWN).map((job) => h("li", {"data-late": job.id},
      h("span", {}, Placing.line(job, QueueTab.reason(job))), jump(job.id))),
    more > 0 ? h("li", {class: "muted"}, `and ${more} more in the queue`) : null);
  }

  /**
   * @returns nothing; it raises one notice for every job past policy.warn_minutes (380). Another set of jobs replaces
   * an open one; closed, it comes back only once another job waits too long. Waiting alone moves no job.
   */
  function noticeLate() {
    const jobs = Placing.late(state.queue_jobs);
    const ids = jobs.map((job) => job.id).sort().join(" ");
    const open = placingPage.notice;
    const before = placingPage.seen.split(" ");
    const replaces = Boolean(open) && open.isConnected && ids !== placingPage.seen;
    if (replaces) {
      closeNotice(open);
    }
    if (ids && (replaces || jobs.some((job) => !before.includes(job.id)))) {
      placingPage.notice = notice({title: Placing.title(jobs), tone: "wait", attrs: {"data-late-jobs": ids}, hint: "Close this warning; the jobs keep waiting", body: [lateList(jobs)]});
    }
    placingPage.seen = ids;
  }

  /**
   * @returns {HTMLElement|null} the same jobs in the Now view of the queue, null without one.
   */
  function lateLines() {
    const jobs = Placing.late(shownQueueJobs());
    return jobs.length ? h("section", {class: "stack", "aria-label": "Jobs that wait too long"}, h("p", {role: "status"}, Placing.title(jobs)), lateList(jobs)) : null;
  }

  /**
   * @returns {HTMLElement|null} why the open tasks stand in the order of their names, null while they are ranked (380).
   */
  function unrankedLine() {
    return state.unranked ? h("p", {class: "muted", role: "alert", "data-unranked": ""}, icon("bi-exclamation-triangle"),` ${state.unranked}`) : null;
  }

  function rankRow(circle, at, count, move) {
    const step = (by, label, glyph) => h("button", {type: "button", class: "btn small ghost icon-only", "data-rank-step": `${circle.id}:${by}`, disabled: at + by < 0 || at + by >= count, ...named(`${label} ${circle.name}`), on: {click: () => move(circle.id, by)}}, icon(glyph));
    return h("li", {"data-rank": circle.id}, h("span", {}, `${at + 1}. ${circle.name}`), step(-1, "Up:", "bi-chevron-up"), step(1, "Down:", "bi-chevron-down"));
  }

  /**
   * @returns {HTMLElement} the section that ranks the circles (380); the order counts once the passkey signed it.
   */
  function circleOrderBlock() {
    const {circles, ranked} = circlesPage.view;
    const signed = Placing.order(circles, ranked);
    const order = Placing.order(circles, placingPage.order || ranked);
    const named = new Map(circles.map((circle) => [circle.id, circle]));
    const move = (id, by) => {
      placingPage.order = Placing.moved(order, id, by);
      drawCircles();
      const keys = [`${id}:${by}`, `${id}:${-by}`].map((key) => circlesPage.dom.querySelector(`[data-rank-step="${key}"]`));
      const next = keys.find((button) => button && !button.disabled);
      if (next) {
        next.focus();
      }
    };
    const list = h("ol", {class: "circle-ranks", "aria-label": "Circles in their rank"});
    const pages = pagedInto("circles-order", list, order.map((id, at) => rankRow(named.get(id), at, order.length, move)));
    const sign = () => signCircles([["order", ...order]], `Rank the circles: ${order.map((id) => named.get(id).name).join(", ")}`);
    return h("section", {class: "card stack", "aria-label": "Order of the circles"},
      h("h2", {}, icon("bi-sort-down"), " Order of the circles"),
      h("p", {class: "muted"}, "The tasks of a circle go before those of the ones below it. Inside one circle the order of the agents decides. An absolute priority still goes first."),
      list, pages,
      h("div", {class: "actions"}, h("button", {type: "button", class: "btn accept", "data-rank-sign": "", disabled: ranked.length === order.length && order.join(" ") === signed.join(" "), "data-tip": "Ranks the circles in this order, with your passkey", on: {click: sign}}, icon("bi-key"), "Sign this order")));
  }
