const QueueClock = (() => {
  "use strict";
  const {MOTION_MS, held} = typeof QueueTab === "object" ? QueueTab : require("./queuetab.js");
  const MODES = [
    {id: "row", label: "Row", icon: "bi-distribute-horizontal", hint: "Row: every job in grant order on one line, gliding at the Row speed"},
    {id: "clock", label: "Clock", icon: "bi-clock", hint: "Clock: the waiting jobs share the dial by slot, the next one at 12 o'clock; the centre shows the running job, the load and the counts"},
    {id: "harbour", label: "Harbour", icon: "bi-water", hint: "Harbour: opens the busy picture on its crane queue", screen: "harbour"},
  ];
  const KEY = "kvb-orchestrator.queue-mode";
  const FULL = 360;
  const DOTS_ABOVE = 24;
  const COUNTS = [
    {key: "running", label: "Running", icon: "bi-play-fill"},
    {key: "waiting", label: "Waiting", icon: "bi-hourglass-split"},
    {key: "held", label: "Held", icon: "bi-sign-stop"},
  ];
  const SHOW_KEY = "kvb-orchestrator.queue-clock-shows";
  const SHOW_HINTS = {
    running: "Running: show the running jobs, counter-clockwise before 12 o'clock",
    waiting: "Waiting: show the waiting jobs, clockwise from 12 o'clock",
  };
  const SHOWS = COUNTS.filter((spec) => spec.key in SHOW_HINTS).map((spec) => ({...spec, hint: SHOW_HINTS[spec.key]}));

  /**
   * @param value - what the browser kept for the mode switch.
   * @returns {string} value when it names a mode the queue view draws itself, Row or Clock, else "row", the default; Harbour
   * opens a screen of its own and is never kept.
   */
  const mode = (value) => (MODES.some((entry) => entry.id === value && !entry.screen) ? value : MODES[0].id);

  /**
   * @param value - what the browser kept for the group switches of the dial (361).
   * @returns {Object} {running, waiting}: each group shown unless value holds false for it.
   */
  const shows = (value) => Object.fromEntries(SHOWS.map((spec) => [spec.key, !(value && value[spec.key] === false)]));

  /**
   * @param slot - a card's place on the dial, 0 for the next job to run.
   * @param count - how many cards share the dial.
   * @returns {number} its angle in degrees clockwise from 12 o'clock: slot × 360 / count; 0 without a card.
   */
  const angle = (slot, count) => (count > 0 ? (slot * FULL) / count : 0);

  /**
   * @param count - how many cards share the dial.
   * @returns {boolean} whether they show as dots with a hover card: above DOTS_ABOVE.
   */
  const dotted = (count) => count > DOTS_ABOVE;

  const finite = (value) => typeof value === "number" && Number.isFinite(value);

  /**
   * @param job - a row of state.queue_jobs.
   * @param now - epoch seconds.
   * @returns {number} the share of its kind's p85 run seconds a running job has used (316), -1 without a grant or a p85.
   */
  const used = (job, now) => (job && finite(job.granted) && finite(job.p85_s) && job.p85_s > 0 ? (now - job.granted) / job.p85_s : -1);

  /**
   * @param cards - QueueTab.cards() of the shown jobs: the running ones first, then the waiting ones by position.
   * @param jobs - the shown rows of state.queue_jobs, by id the run time of each running card.
   * @param now - epoch seconds.
   * @param shown - shows() of the toolbar switches.
   * @returns {Object} {ring, dots}: ring the shown cards on one dial of equal slots in slot order as {id, slot, angle, card,
   * arc}: the waiting cards clockwise from 12 o'clock in queue order, slot 0 the next to run, the running ones
   * counter-clockwise before 12 at negative angles, the one with the highest used() share nearest 12, each with its arc();
   * dots dotted() of the ring.
   */
  function layout(cards, jobs, now, shown) {
    const byId = new Map(jobs.map((job) => [job.id, job]));
    const waiting = shown.waiting ? cards.filter((card) => card.status === "waiting") : [];
    const running = shown.running ? cards.filter((card) => card.status === "active").map((card, at) => ({card, at, share: used(byId.get(card.id), now)}))
      .sort((one, other) => other.share - one.share || one.at - other.at).map((one) => one.card) : [];
    const count = waiting.length + running.length;
    const ring = waiting.map((card, slot) => ({id: card.id, slot, angle: angle(slot, count), card, arc: null}));
    running.forEach((card, rank) => ring.push({id: card.id, slot: count - 1 - rank, angle: -angle(rank + 1, count), card, arc: arc(byId.get(card.id), now)}));
    return {ring: ring.sort((one, other) => one.slot - other.slot), dots: dotted(count)};
  }

  /**
   * @param target - the angle of the card's slot.
   * @returns {Object} {from, to}, each {angle, opacity}: a card joining the dial starts unseen at 12 o'clock and turns to
   * its slot, fully shown; 12 o'clock is 0 for a slot on the right half and FULL for one on the left, so no card turns
   * more than half the dial, and one joining at slot 0 only fades in.
   */
  const enter = (target) => ({from: {angle: target > FULL / 2 ? FULL : 0, opacity: 0}, to: {angle: target, opacity: 1}});

  /**
   * @param from - the angle the card shows at.
   * @param count - how many cards shared the dial with it.
   * @returns {Object} {from, to}, each {angle, opacity}: a leaving card turns from its angle past 12 o'clock by one slot of
   * count and fades out.
   */
  const leave = (from, count) => ({from: {angle: from, opacity: 1}, to: {angle: -FULL / Math.max(1, count), opacity: 0}});

  /**
   * @param cards - QueueTab.cards() of the shown jobs.
   * @param jobs - the shown rows of state.queue_jobs.
   * @returns {Object} the centre of the dial: {title, load, counts}; title the headline of the first running card, "" while
   * none runs or its headline is empty; load the host's busy CPU in whole percent, 100 less the free cpu_percent the first row carrying one names,
   * null without one; counts {running, waiting, held}: the running cards, the waiting ones nothing holds and the waiting
   * ones QueueTab.held() names held, as the Row reads their reasons.
   */
  function centre(cards, jobs) {
    const waiting = cards.filter((card) => card.status === "waiting");
    const holds = jobs.filter(held).length;
    const free = jobs.map((job) => job.free && job.free.cpu_percent).find(finite);
    const running = cards.filter((card) => card.status === "active");
    return {title: running.length && running[0].headline ? String(running[0].headline) : "", load: free === undefined ? null : Math.min(100, Math.max(0, Math.round(100 - free))),
      counts: {running: running.length, waiting: waiting.length - holds, held: holds}};
  }

  const TONES = {ok: "var(--ok)", amber: "var(--warn)", red: "var(--bad)"};

  /**
   * @param job - a row of state.queue_jobs.
   * @param now - epoch seconds.
   * @returns {Object|null} the ring arc of a running job (316): {percent, tone, colour}; percent its run so far over the
   * p85 run seconds of its kind (p85_s), full at p85; tone "ok", "amber" past p85 and "red" past p95 (p95_s); null for
   * a job that does not run or whose kind has no p85 yet.
   */
  function arc(job, now) {
    if (!job || job.status !== "active" || !finite(job.granted) || !finite(job.p85_s) || job.p85_s <= 0) {
      return null;
    }
    const ran = Math.max(0, now - job.granted);
    const tone = finite(job.p95_s) && ran > job.p95_s ? "red" : ran > job.p85_s ? "amber" : "ok";
    return {percent: Math.min(100, Math.round((100 * ran) / job.p85_s)), tone, colour: TONES[tone]};
  }

  /**
   * @param item - a dial item.
   * @param at - {angle, opacity} it shows.
   */
  function place(item, at) {
    item.style.setProperty("--angle", `${at.angle}deg`);
    item.style.opacity = String(at.opacity);
    item.dataset.angle = String(at.angle);
  }

  /**
   * @param item - a dial item.
   * @param fresh - what this draw builds for it.
   * Keeps the node the item shows, and its focus with it, while fresh holds the same content, taking over only fresh's
   * attributes but style, such as a newer tooltip, as the nonce CSP drops a style attribute; other content replaces it.
   */
  function show(item, fresh) {
    const current = item.firstElementChild;
    if (!current || current.tagName !== fresh.tagName || current.innerHTML !== fresh.innerHTML) {
      item.replaceChildren(fresh);
      return;
    }
    const names = (node) => node.getAttributeNames().filter((name) => name !== "style");
    names(current).filter((name) => !fresh.hasAttribute(name)).forEach((name) => current.removeAttribute(name));
    names(fresh).filter((name) => current.getAttribute(name) !== fresh.getAttribute(name)).forEach((name) => current.setAttribute(name, fresh.getAttribute(name)));
  }

  /**
   * @param list - the dial's list.
   * @param item - an item of the ring.
   * @param next - the node the item belongs before: the one after the item placed last, null at the end.
   * @returns {Node|null} the node the following item belongs before. Moves the item there only when it stands elsewhere,
   * so the list reads in slot order; leaving items keep their place.
   */
  function order(list, item, next) {
    let at = next;
    while (at && at !== item && at.classList.contains("is-leaving")) {
      at = at.nextElementSibling;
    }
    if (at !== item) {
      list.insertBefore(item, at);
    }
    return item.nextElementSibling;
  }

  /**
   * @param list - the dial's list; its items keep their place between draws, so a changed angle glides by its CSS
   * transition of MOTION_MS (QueueTab.MOTION_MS), which the page sets as --motion on its root.
   * @param view - layout() of the shown cards.
   * @param kit - {make, calm}: make(entry) builds what an item of a ring entry shows; calm skips every motion.
   * Keeps one item per ring entry in slot order, with its place and the ring's size for assistive technology, and
   * replaces what an item shows only when its content changed. A joining card starts unseen at 12 o'clock before it
   * turns to its slot, also into an emptied dial; every staying item moves to its new angle; a leaving one turns past
   * 12 o'clock while it fades, removed after MOTION_MS. Only the list's first draw and a calm one place each item at once.
   * An item that held the focus keeps it.
   */
  function paint(list, view, kit) {
    const doc = list.ownerDocument;
    const shown = [...list.children].filter((node) => !node.classList.contains("is-leaving"));
    const items = new Map(shown.map((node) => [node.dataset.job, node]));
    const ids = new Set(view.ring.map((entry) => entry.id));
    const focused = shown.find((node) => node.contains(doc.activeElement)) || null;
    const still = kit.calm || !Object.hasOwn(list.dataset, "painted");
    list.dataset.painted = "";
    list.style.setProperty("--n", String(Math.max(2, view.ring.length)));
    list.classList.toggle("is-dotted", view.dots);
    const joined = [];
    let next = list.firstElementChild;
    for (const entry of view.ring) {
      const item = items.get(entry.id) || doc.createElement("li");
      const east = ((entry.angle % FULL) + FULL) % FULL < FULL / 2;
      item.className = ["queue-clock-item", view.dots ? `is-dot ${east ? "is-east" : "is-west"}` : "", entry.card.status === "active" ? "is-running" : ""].filter(Boolean).join(" ");
      item.style.setProperty("--arc", entry.arc ? String(entry.arc.percent) : "0");
      item.style.setProperty("--arc-colour", entry.arc ? entry.arc.colour : "var(--ok)");
      item.dataset.job = entry.id;
      item.dataset.slot = String(entry.slot);
      item.setAttribute("aria-posinset", String(entry.slot + 1));
      item.setAttribute("aria-setsize", String(view.ring.length));
      show(item, kit.make(entry));
      if (!items.has(entry.id) && !still) {
        place(item, enter(entry.angle).from);
        joined.push([item, entry]);
      } else {
        place(item, {angle: entry.angle, opacity: 1});
      }
      next = order(list, item, next);
    }
    for (const item of shown.filter((node) => !ids.has(node.dataset.job))) {
      if (kit.calm) {
        item.remove();
        continue;
      }
      item.classList.add("is-leaving");
      item.inert = true;
      item.setAttribute("aria-hidden", "true");
      place(item, leave(Number(item.dataset.angle), shown.length).to);
      list.ownerDocument.defaultView.setTimeout(() => item.remove(), MOTION_MS);
    }
    if (joined.length) {
      list.getBoundingClientRect();
      joined.forEach(([item, entry]) => place(item, enter(entry.angle).to));
    }
    if (focused && ids.has(focused.dataset.job) && !focused.contains(doc.activeElement)) {
      focused.firstElementChild.focus({preventScroll: true});
    }
  }

  return {MODES, KEY, FULL, DOTS_ABOVE, COUNTS, SHOW_KEY, SHOWS, TONES, mode, shows, angle, dotted, used, layout, enter, leave, centre, arc, paint};
})();
if (typeof module === "object" && module.exports) {
  module.exports = QueueClock;
}
