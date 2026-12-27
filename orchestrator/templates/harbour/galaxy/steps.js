const HarbourGalaxySteps = (() => {
  "use strict";
  const SLOW_MS = 5000;
  const TICK_MS = 250;
  const FADE_MS = 600;
  const PLAN = [["three", "Load 3D engine"], ["renderer", "Start renderer"], ["data", "Load data"], ["build", "Build scene"], ["frame", "First frame"]];
  const MARKS = {pending: "\u25cb", running: "\u25b6", done: "\u2714", failed: "\u2716"};
  const RESTARTABLE = ["pending", "failed"];

  /**
   * @param {Array[]} plan [id, label] of every step in order.
   * @param {number} slowMs the milliseconds after which a step counts as slow.
   * @returns {Object} the state {slowMs, steps}: every step pending, with no sub-steps.
   */
  const create = (plan, slowMs) => ({slowMs, steps: plan.map(([id, label]) => ({id, label, status: "pending", startedAt: null, endedAt: null, error: "", subs: []}))});

  const find = (state, id) => state.steps.find((step) => step.id === id) || null;

  /**
   * @param {Object} state create()'s state.
   * @param {string} id the step.
   * @param {number} now the clock in milliseconds.
   * @returns {boolean} whether the step began running: only a pending or failed step does, so a retry starts it over.
   */
  function start(state, id, now) {
    const step = find(state, id);
    if (!step || !RESTARTABLE.includes(step.status)) {
      return false;
    }
    Object.assign(step, {status: "running", startedAt: now, endedAt: null, error: "", subs: []});
    return true;
  }

  /**
   * @param {Object} state create()'s state.
   * @param {string} id the step.
   * @param {number} now the clock in milliseconds.
   * @returns {boolean} whether a running step is done now.
   */
  function finish(state, id, now) {
    const step = find(state, id);
    if (!step || step.status !== "running") {
      return false;
    }
    Object.assign(step, {status: "done", endedAt: now});
    return true;
  }

  /**
   * @param {Object} state create()'s state.
   * @param {string} id the step.
   * @param {*} error what went wrong: an Error, a message or anything printable.
   * @param {number} now the clock in milliseconds.
   * @returns {boolean} whether a running step failed now, its error message kept on it.
   */
  function fail(state, id, error, now) {
    const step = find(state, id);
    if (!step || step.status !== "running") {
      return false;
    }
    Object.assign(step, {status: "failed", endedAt: now, error: String(error && error.message ? error.message : error)});
    return true;
  }

  /**
   * @param {Object} state create()'s state.
   * @param {string} id the step.
   * @param {string} label the sub-step or request.
   * @param {number} ms how long it took.
   * @returns {boolean} whether a running step took the sub-step in.
   */
  function note(state, id, label, ms) {
    const step = find(state, id);
    if (!step || step.status !== "running") {
      return false;
    }
    step.subs.push({label, ms});
    return true;
  }

  /**
   * @param {Object} step a step of the state.
   * @param {number} now the clock in milliseconds.
   * @returns {number} the milliseconds it ran: up to now while running, to its end when finished, 0 before it began.
   */
  function elapsed(step, now) {
    if (step.startedAt === null) {
      return 0;
    }
    return (step.endedAt === null ? now : step.endedAt) - step.startedAt;
  }

  const seconds = (ms) => `${(Math.max(0, ms) / 1000).toFixed(1)} s`;

  /**
   * @param {Object} state create()'s state.
   * @param {number} now the clock in milliseconds.
   * @returns {Object[]} one row per step {id, mark, label, status, text, slow, error, subs}: slow marks a step that ran
   * (or runs) for the threshold or longer, text its seconds, subs the {label, text} of every sub-step.
   */
  const rows = (state, now) => state.steps.map((step) => ({
    id: step.id, mark: MARKS[step.status], label: step.label, status: step.status, error: step.error,
    text: step.status === "pending" ? "" : seconds(elapsed(step, now)),
    slow: step.status !== "pending" && elapsed(step, now) >= state.slowMs,
    subs: step.subs.map((sub) => ({label: sub.label, text: seconds(sub.ms), slow: sub.ms >= state.slowMs})),
  }));

  /**
   * @param {Object} state create()'s state.
   * @returns {boolean} whether every step is done.
   */
  const complete = (state) => state.steps.every((step) => step.status === "done");

  /**
   * @param {Object} state create()'s state.
   * @param {string} id the step that takes the sub-steps.
   * @param {Iterator<string>} phases the work, one unit per yielded name.
   * @param {Function} clock () => milliseconds.
   * @param {Function} pause () => a Promise that settles once the browser had a frame to paint.
   * @returns {Promise<void>} resolves when the work ended, with every unit timed on the step and the browser given a
   * frame after each, so the page paints between units and no one task holds the tab; rejects with what the work threw.
   */
  async function drive(state, id, phases, clock, pause) {
    let mark = clock();
    for (let item = phases.next(); !item.done; item = phases.next()) {
      note(state, id, item.value, clock() - mark);
      await pause();
      mark = clock();
    }
  }

  const nextFrame = () => new Promise((resolve) => window.requestAnimationFrame(() => resolve()));

  function node(tag, cls, text) {
    const made = document.createElement(tag);
    made.className = cls;
    made.textContent = text;
    return made;
  }

  function paintRow(item, row) {
    const slow = row.slow && row.status !== "pending";
    item.dataset.status = row.status;
    item.dataset.slow = String(slow);
    item.querySelector(".galaxy-step-mark").textContent = row.mark;
    item.querySelector(".galaxy-step-mark").setAttribute("aria-label", row.status);
    const secs = item.querySelector(".galaxy-step-secs");
    secs.textContent = row.text;
    secs.setAttribute("aria-hidden", String(row.status === "running"));
    item.querySelector(".galaxy-step-error").textContent = row.error;
    const subs = item.querySelector(".galaxy-step-subs");
    subs.replaceChildren(...row.subs.map((sub) => node("li", sub.slow ? "galaxy-step-sub slow" : "galaxy-step-sub", `${sub.label} ${sub.text}`)));
  }

  function rowNode(row) {
    const item = document.createElement("li");
    item.className = "galaxy-step";
    item.append(node("span", "galaxy-step-mark", ""), node("span", "galaxy-step-label", row.label), node("span", "galaxy-step-secs", ""),
      node("span", "galaxy-step-error", ""), document.createElement("ul"));
    item.lastChild.className = "galaxy-step-subs";
    return item;
  }

  /**
   * @param {HTMLElement} host the Galaxy stage the overlay and its toggle sit in.
   * @param {Function} clock () => milliseconds.
   * @param {Function} still () => whether reduced motion is on: the overlay then goes without fading.
   * @param {Function} leave (element) => takes it out of the page the way the page lets things leave (vanish()).
   * @returns {Object} the controller {state, start(id), finish(id), fail(id, error), note(id, label, ms), read(fetcher,
   * request), build(scene, world, tier), dispose()}: it shows the steps from now on in a role=status overlay (polite),
   * ticks the seconds of a running step, fades the overlay out once the last step is done and leaves a "Load times"
   * toggle that reopens the last timings. Every call is safe after dispose().
   */
  function attach(host, clock, still, leave) {
    const state = create(PLAN, SLOW_MS);
    const list = document.createElement("ol");
    list.className = "galaxy-steps-list";
    const panel = document.createElement("div");
    panel.className = "galaxy-steps";
    panel.setAttribute("role", "status");
    panel.setAttribute("aria-live", "polite");
    panel.setAttribute("aria-label", "Galaxy loading steps");
    panel.append(node("p", "galaxy-steps-title", "Opening the galaxy"), list);
    const items = state.steps.map((step) => list.appendChild(rowNode(step)));
    const toggle = node("button", "btn small galaxy-steps-toggle", "Load times");
    toggle.type = "button";
    toggle.setAttribute("aria-expanded", "true");
    host.append(panel, toggle);
    let timer = 0;
    let fading = 0;
    let gone = false;

    const show = (open) => {
      panel.dataset.state = open ? "open" : "closed";
      panel.hidden = !open;
      toggle.setAttribute("aria-expanded", String(open));
    };
    const draw = () => {
      if (gone) {
        return;
      }
      rows(state, clock()).forEach((row, index) => paintRow(items[index], row));
      const busy = state.steps.some((step) => step.status === "running");
      if (!busy && timer) {
        window.clearInterval(timer);
        timer = 0;
      }
      if (complete(state) && !fading) {
        panel.dataset.state = "fading";
        fading = window.setTimeout(() => show(false), still() ? 0 : FADE_MS);
      }
    };
    const ticking = () => {
      if (!timer && !gone) {
        timer = window.setInterval(draw, TICK_MS);
      }
    };
    const act = (change) => (...args) => {
      const changed = change(state, ...args);
      if (changed) {
        ticking();
      }
      draw();
      return changed;
    };
    toggle.addEventListener("click", () => {
      draw();
      show(panel.hidden);
    });
    const api = {
      state,
      start: (id) => act(start)(id, clock()),
      finish: (id) => act(finish)(id, clock()),
      fail: (id, error) => act(fail)(id, error, clock()),
      note: (id, label, ms) => act(note)(id, label, ms),
      async read(fetcher, request) {
        const began = clock();
        const answer = await fetcher(request.url);
        const outcome = answer.status ? ` (${answer.status})` : " (no answer)";
        api.note("data", `${request.url}${answer.ok ? "" : outcome}`, clock() - began);
        return answer;
      },
      async build(scene, world, tier) {
        api.start("build");
        try {
          await drive(state, "build", scene.phases(world, tier), clock, nextFrame);
        } catch (error) {
          api.fail("build", error);
          return false;
        }
        api.finish("build");
        api.start("frame");
        return true;
      },
      dispose() {
        gone = true;
        window.clearInterval(timer);
        window.clearTimeout(fading);
        leave(panel);
        leave(toggle);
      },
    };
    show(true);
    draw();
    return api;
  }

  return {PLAN, SLOW_MS, create, start, finish, fail, note, elapsed, rows, complete, drive, attach};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourGalaxySteps;
}
