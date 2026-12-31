const HarbourLegend = (() => {
  "use strict";
  const SECTIONS = [["yard", "In the yard"], ["workers", "Agents"], ["ship", "Slipway ship"], ["carriers", "Carriers"], ["marks", "Marks"]];
  const MARKS = {
    unknown: ["Release state unknown", "A question mark over a slipway: the hub cannot read that repository's release state now; the ship shows what it knew last."],
    alarm: ["Mayday glow", "The picture's edge glows red while a mayday is under way."],
    query: ["Reading unknown", "A question mark over the forge, the warehouse or a pilot boat: the hub cannot read that reading now."],
  };
  const KINDS = {
    pier: ["Pier", "One repository: its pier, its shed of workbenches and the slipway of its ship."],
    station: ["Station", "A part of the hub; closer in, its caption says what it stands for. The forge burns a big fire above the CPU band; the warehouse stacks one more crate for each memory stage."],
    railway: ["Crane queue", "Jobs wait in line on wagons for the shared test machine."],
    operator: ["Operator", "You, at the desk in the harbour master's office; the pile is the Match cards waiting, the wax seal stands ready while commits wait for it."],
    worker: ["Worker", "An agent; its place and pose show what it does: on the phone while a call to it waits unread, carrying while its job waits for the crane, reading while its operator row runs; it sounds the alarm while its mayday is under way."],
    apprentice: ["Apprentice", "A helper agent working beside the agent that started it."],
    guest: ["Guest", "Someone from outside who brings changes by rowboat."],
    person: ["Person", "A person on the team, not an agent, by the harbour master's office."],
    crate: ["Crate", "A job in the crane queue; the crane runs it when its turn comes."],
    review: ["Review run", "A crate at the inspection shed. Before the shed it waits, its plate shows the place in the crane queue; inside, one lamp per lens: … waiting, ▶ running, ✓ clean, ! findings, » skipped. The wax seal shows the verdict, ✓ clean, ! blocked, ~ waived, and the crate stands at its repository's pier."],
    boom: ["Boom", "A hold: the barrier stops every crate behind it."],
    boat: ["Boat", "A pilot boat at every pier flies its repository's CI flag: green passing, red failing, amber running. A pilot cutter is an open hotfix; a supply barge brings a pier's open Dependabot updates; the coast guard is out while credential leaks stay open."],
    bench: ["Bench gear", "Closer in, every workbench has a radio and a telephone; its notebook shows the agent's task and key results, and the ticker on the wall the last line of its running operator row, red once it failed. The tool board lights the tools and skills the agent used in the last hour; the boards on the bench are the files of its commit waiting for review, a long board for a big change."],
    island: ["Server island", "On the horizon, one island per repository deployed last, newest first; it reads as a problem when that deploy failed."],
  };
  const SHIFTS = {
    working: ["Working", "Saws at its workbench; hammers while its test runs on the crane."],
    unreachable: ["Unreachable","Waits at its workbench and does not answer."],
    idle: ["Idle", "Stands in the break room, waiting for work."],
    drained: ["Drained","Sleeps in the bunkhouse and starts nothing new."],
    suspended: ["Suspended", "Sleeps in the bunkhouse; its work is parked."],
  };
  const SHIP = {
    "ship-keel": ["Keel", "The first change merged since the last release."],
    "ship-ribs": ["Ribs", "More changes merged: the hull is framed."],
    "ship-hull": ["Hull", "Enough changes merged to plank the hull."],
    "ship-masts": ["Masts", "The changelog is written."],
    "ship-sails": ["Sails", "Tests and checks are green: ready to release."],
    "ship-sailing": ["Flag", "Tagged: the release sails off with its version on the flag."],
  };
  const CARRIERS = {
    letter: {label: "Letter", means: "Flies into the mailbox of the worker it is for; the mailbox flag stays up and a counter shows how many wait until they are read.", one: "letter", many: "letters"},
    telephone: {label: "Telephone", means: "Rings in the hand of the worker called; a line joins the two.", one: "call", many: "calls"},
    newspaper: {label: "Newspaper", means: "Flies from the lighthouse to every worker it reaches and lies beside them until it is read.", one: "newsletter", many: "newsletters"},
    waves: {label: "Waves", means: "Go out from the lighthouse; every worker they reach blinks once.", one: "broadcast", many: "broadcasts"},
    siren: {label: "Siren", means: "Sounds at the sender; every worker looks up.", one: "mayday", many: "maydays"},
    beacon: {label: "Beacon", means: "Lights up at the sender.", one: "pan-pan call", many: "pan-pan calls"},
    shield: {label: "Shield", means: "A light flashes on the lighthouse and a shield shows over every pier.", one: "security warning", many: "security warnings"},
    crate: {label: "Crate", means: "The crane lifts the crate whose turn it is.", one: "job started", many: "jobs started"},
    sheet: {label: "Operator row", means: "Stamped at the operator's desk, then flies back to the worker who asked.", one: "operator row done", many: "operator rows done"},
    card: {label: "Match card", means: "Drops onto the pile on the operator's desk.", one: "Match card", many: "Match cards"},
  };

  const pick = (table, key) => (Object.hasOwn(table, key) ? table[key] : [key, ""]);

  /**
   * @param {Object} tables the tables the picture draws from: kinds, the entity kinds of HarbourLayout.TAGS; shifts,
   * HarbourModel.PLACES; ship, HarbourShip.STAGES then HarbourShip.SAILING; classes, the Radio page's RADIO_CLASSES;
   * carriers, the carriers of HarbourCarriers.SECONDS; marks, the marks over the picture, HarbourEngine.MARKS the motion
   * view sets then HarbourLayout.QUERY the layout paints.
   * @returns {Object[]} one row {section, key, label, text, icon, tone} per entry of those tables, in their order: every
   * kind, every shift, every ship art, every radio class that has a carrier (its label, icon and tone from the table),
   * every carrier no radio class draws, then every mark; a key this module has no words for keeps its row with the key
   * as label.
   */
  function rows(tables) {
    const row = (section, key, [label, text], extra = {}) => ({section, key, label, text, icon: "", tone: "", ...extra});
    const radio = Object.entries(tables.classes).filter(([, entry]) => entry && entry.carrier);
    const drawn = new Set(radio.map(([, entry]) => entry.carrier));
    const words = (carrier) => (Object.hasOwn(CARRIERS, carrier) ? CARRIERS[carrier] : {label: carrier, means: `Drawn as ${carrier}.`});
    return [
      ...tables.kinds.map((kind) => row("yard", kind, pick(KINDS, kind))),
      ...Object.keys(tables.shifts).map((shift) => row("workers", shift, pick(SHIFTS, shift))),
      ...tables.ship.map((name) => row("ship", name, pick(SHIP, name))),
      ...radio.map(([cls, entry]) => row("carriers", cls, [entry.label, words(entry.carrier).means], {icon: entry.icon, tone: entry.tone})),
      ...tables.carriers.filter((carrier) => !drawn.has(carrier)).map((carrier) => row("carriers", carrier, [words(carrier).label, words(carrier).means])),
      ...tables.marks.map((mark) => row("marks", mark, pick(MARKS, mark))),
    ];
  }

  /**
   * @param {string} carrier a carrier of HarbourCarriers.SECONDS.
   * @param {number} count how many of it.
   * @returns {string} the count in plain words, such as "3 letters" or "1 call"; an unknown carrier keeps its name.
   */
  function noun(carrier, count) {
    const words = Object.hasOwn(CARRIERS, carrier) ? CARRIERS[carrier] : {one: carrier, many: carrier};
    return `${count} ${count === 1 ? words.one : words.many}`;
  }

  return {SECTIONS, KINDS, SHIFTS, SHIP, CARRIERS, MARKS, rows, noun};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourLegend;
}
