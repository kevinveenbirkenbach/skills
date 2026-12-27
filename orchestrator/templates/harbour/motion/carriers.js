const HarbourCarriers = (() => {
  "use strict";
  const SECONDS = {letter: 3, telephone: 4, newspaper: 3, waves: 3, shield: 6, beacon: 6, siren: 8, crate: 2.5, sheet: 3, card: 1.5};
  const ARC = 0.3;
  const ARC_MAX = 6;
  const BLINK = 0.3;
  const STAMP = 0.2;
  const SHAKE = 0.06;
  const DROP = 3;
  const ROW_TONES = {true: "ok", false: "bad"};
  const GONE = "gone";

  const ease = (p) => p * p * (3 - 2 * p);
  const centre = (box) => ({x: box.x + box.w / 2, y: box.y + box.h / 2});

  /**
   * @param {Object} box a world box.
   * @returns {Object} {x, y}: its centre a third down from the top, where a figure holds what it sends.
   */
  const hand = (box) => ({x: box.x + box.w / 2, y: box.y + box.h / 3});

  /**
   * @param {Object} box a worker's figure box.
   * @param {number[]} size [w, h] of the mailbox art.
   * @returns {Object} the mailbox's box: left of the figure, standing on its floor.
   */
  const mailbox = (box, size) => ({x: box.x - size[0] - 0.05, y: box.y + box.h - size[1], w: size[0], h: size[1]});

  /**
   * @param {Object} box a worker's figure box.
   * @param {number[]} size [w, h] of the newspaper art.
   * @returns {Object} the newspaper's box: right of the figure, on its floor.
   */
  const newspaper = (box, size) => ({x: box.x + box.w, y: box.y + box.h - size[1], w: size[0], h: size[1]});

  /**
   * @param {Object} scene a Harbour scene with its entities.
   * @param {Object} table the parsed sprites.json.
   * @returns {Object} {people, workers, piers, lighthouse, desk, noticeboard, railway, sizes}: people the drawn
   * principals by key, each its entity, every entity the layout gives a figure; workers [{key, id, names, box}] the
   * agents at a bench, in the break room or on night shift; piers the pier entities; the lighthouse's lamp, the
   * operator's desk, the noticeboard and the crane queue's box, each null when the scene lacks it; sizes the [w, h] of
   * the mailbox and the newspaper.
   */
  function anchors(scene, table) {
    const entities = (scene && scene.entities) || [];
    const byId = new Map(entities.map((entity) => [entity.id, entity]));
    const people = new Map();
    entities.filter((entity) => entity.figure && entity.principals.length).forEach((entity) => {
      if (!people.has(entity.principals[0])) {
        people.set(entity.principals[0], entity);
      }
    });
    const workers = entities.filter((entity) => entity.kind === "worker").map((entity) => ({key: entity.principals[0], id: entity.id, names: [entity.label], box: entity.box}));
    const lighthouse = byId.get("station:lighthouse");
    const operator = entities.find((entity) => entity.kind === "operator") || byId.get("station:harbour-office");
    const board = byId.get("station:noticeboard");
    const railway = byId.get("queue:railway");
    const size = (name) => table.sprites.find((entry) => entry.name === name).world;
    return {
      people, workers, piers: entities.filter((entity) => entity.kind === "pier"),
      lighthouse: lighthouse ? {x: lighthouse.box.x + lighthouse.box.w / 2, y: lighthouse.box.y + lighthouse.box.h * 0.15} : null,
      desk: operator ? {x: operator.box.x + operator.box.w + 1.2, y: operator.box.y + operator.box.h * 0.6} : null,
      noticeboard: board ? centre(board.box) : null,
      railway: railway ? railway.box : null,
      sizes: {mailbox: size("mailbox"), newspaper: size("newspaper")},
    };
  }

  /**
   * @param {Object} from {x, y} where the carrier starts.
   * @param {Object} to {x, y} where it lands.
   * @param {number} p its share of the flight done, 0 to 1.
   * @returns {Object} {x, y} on an eased arc that rises ARC of the distance, at most ARC_MAX, half way.
   */
  function flight(from, to, p) {
    const e = ease(p);
    const lift = Math.min(ARC_MAX, ARC * Math.hypot(to.x - from.x, to.y - from.y)) * 4 * p * (1 - p);
    return {x: from.x + (to.x - from.x) * e, y: from.y + (to.y - from.y) * e - lift};
  }

  /**
   * @param {Object} event a history event.
   * @param {Object} classes the Radio page's table of radio classes.
   * @returns {string|null} what draws the event: the table's carrier for a radio row, its grant row's for a queue
   * grant, sheet for an operator row's result, card for a Match card; null for a tag, which the ship shows.
   */
  function carrierOf(event, classes) {
    if (event.kind === "radio") {
      return classes[event.cls] ? classes[event.cls].carrier : null;
    }
    return {grant: classes.grant ? classes.grant.carrier : null, row: "sheet", card: "card"}[event.kind] || null;
  }

  function radioItems(event, base, at, look) {
    const {p, calm} = look;
    const sender = at.people.get(event.source);
    const from = sender ? hand(sender.box) : at.lighthouse;
    const reached = at.workers.filter((worker) => HarbourFeed.reaches(event, worker));
    const keys = new Set(reached.map((worker) => worker.key));
    const targets = event.all ? [] : event.targets.filter((key) => key !== event.source && !keys.has(key));
    const spare = at.noticeboard || at.lighthouse;
    const each = (place, make) => [...reached.map((worker) => [worker.key, place(worker.box)]),
      ...targets.filter((key) => at.people.has(key)).map((key) => [key, hand(at.people.get(key).box)]),
      ...(spare && targets.some((key) => !at.people.has(key)) ? [[GONE, spare]] : [])].map(([key, spot]) => ({...base, id: `${event.key}>${key}`, to: key, ...make(spot)}));
    const fly = (start) => (end) => ({...flight(start, end, p), trail: [start, end], pin: end});
    const carrier = base.carrier;
    if (carrier === "letter" && from) {
      return each((box) => centre(mailbox(box, at.sizes.mailbox)), fly(from));
    }
    if (carrier === "newspaper" && at.lighthouse) {
      return each((box) => centre(newspaper(box, at.sizes.newspaper)), fly(at.lighthouse));
    }
    if (carrier === "telephone") {
      return each(hand, (ear) => ({x: ear.x + (calm ? 0 : SHAKE * Math.sin(p * 40)), y: ear.y, line: from ? [from, ear] : null, pin: ear}));
    }
    const still = (spot) => ({...spot, pin: spot});
    if (carrier === "waves" && at.lighthouse) {
      const blink = p < BLINK ? reached.map((worker) => ({...base, id: `${event.key}>${worker.key}`, to: worker.key, carrier: "blink", ...still({x: worker.box.x + worker.box.w / 2, y: worker.box.y - 0.3})})) : [];
      return [{...base, ...still(at.lighthouse)}, ...blink];
    }
    if (carrier === "shield" && at.lighthouse) {
      return [{...base, carrier: "flash", ...still(at.lighthouse)}, ...at.piers.map((pier) => ({...base, id: `${event.key}>${pier.id}`, ...still({x: pier.box.x + pier.box.w / 2, y: pier.box.y - 1})}))];
    }
    if (carrier === "beacon" && from) {
      return [{...base, ...still(from)}];
    }
    if (carrier === "siren" && from) {
      return [{...base, ...still(from), alarm: true}, ...at.workers.map((worker) => ({...base, id: `${event.key}>${worker.key}`, carrier: "look", ...still({x: worker.box.x + worker.box.w / 2, y: worker.box.y - 0.3})}))];
    }
    return [];
  }

  function workItems(event, base, at, p) {
    if (base.carrier === "crate" && at.railway) {
      const rail = at.railway;
      const slot = {x: rail.x + rail.w + 1.4, y: rail.y + rail.h - 2.3};
      const hook = {x: rail.x + rail.w / 2, y: rail.y + 3.1};
      return [{...base, ...flight(slot, hook, p), pin: hook}];
    }
    if (base.carrier === "sheet" && at.desk) {
      const asker = [...at.people.values()].find((entity) => entity.kind === "worker" && event.askers.includes(entity.label));
      const to = asker ? hand(asker.box) : at.noticeboard;
      const sheet = to ? [{...base, tone: ROW_TONES[event.ok], ...flight(at.desk, to, p), pin: to}] : [];
      return [...(p < STAMP ? [{...base, id: `${event.key}>stamp`, carrier: "stamp", tone: ROW_TONES[event.ok], ...at.desk, pin: at.desk}] : []), ...sheet];
    }
    if (base.carrier === "card" && at.desk) {
      return [{...base, x: at.desk.x, y: at.desk.y - DROP * (1 - ease(p)), pin: at.desk}];
    }
    return [];
  }

  /**
   * @param {Object} input {events, startOf, hold, anchors, t, calm}: the history's events; startOf(event) the second
   * its motion starts, undefined for one that does not move; hold the seconds a carrier's motion lasts at least, its
   * SECONDS stretched to it; anchors() of the scene; the moment in seconds; calm for reduced motion.
   * @param {Object} classes the Radio page's table of radio classes.
   * @returns {Object[]} every motion under way at t, each bound to its event's key as state: {id, state, kind, carrier,
   * cls, tone, icon, p, x, y, pin, line, trail, alarm, text, route, source, targets, ts, to}; x and y in world units, p
   * the share of its motion done, pin the spot a label stays at under reduced motion and where a flight lands, line
   * [from, to] of a lit line, trail [from, to] of a flight, alarm true for a mayday, route sender → recipients, to the
   * recipient's key or GONE for a recipient no longer drawn, whose carrier goes to the noticeboard.
   */
  function at(input, classes) {
    const {events, startOf, hold, anchors: spot, t, calm} = input;
    const found = [];
    for (const event of events) {
      const carrier = carrierOf(event, classes);
      const start = carrier ? startOf(event) : undefined;
      const lasts = carrier ? Math.max(SECONDS[carrier], hold) : 0;
      if (start === undefined || !(t >= start && t < start + lasts)) {
        continue;
      }
      const p = (t - start) / lasts;
      const row = classes[event.kind === "radio" ? event.cls : event.kind] || {};
      const route = event.kind === "radio" ? `${event.from} → ${event.all ? "all" : event.to.join(", ")}` : "";
      const base = {id: event.key, state: event.key, kind: event.kind, carrier, cls: event.cls || event.kind, tone: row.tone || "neutral", icon: row.icon || "", p,
        line: null, trail: null, alarm: false, text: event.text || "", route, source: event.source || "", targets: event.targets || [], ts: event.ts, to: ""};
      found.push(...(event.kind === "radio" ? radioItems(event, base, spot, {p, calm}) : workItems(event, base, spot, p)));
    }
    return found;
  }

  return {SECONDS, GONE, hand, mailbox, newspaper, anchors, flight, carrierOf, at};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourCarriers;
}
