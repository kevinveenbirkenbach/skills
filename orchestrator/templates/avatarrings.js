const AvatarRings = (() => {
  "use strict";
  const PRIORITIES = {normal: "normal", absolute: "absolute", flexible: "flexible"};
  const ISOLATIONS = {
    none: "none", partly: "partly guarded, one free path reaches the host", sandbox: "sandbox (bubblewrap)", vm: "own VM or container",
    external: "external", unknown: "not reported",
  };
  const LOOK_COLOUR = /^#[0-9a-f]{6}$/;
  const LOOK_STYLES = ["solid", "dashed", "dotted"];
  const RINGS = ["priority", "isolation", "belt"];
  const LEVELS = {none: ["red", "sandbox"], partly: ["red", "sandbox"], sandbox: ["orange", "vm"], vm: ["yellow", "external"], external: ["green", ""], unknown: ["grey", ""]};
  const NEEDS = {sandbox: "a sandbox (bubblewrap)", vm: "an own VM or container", external: "a run outside this host"};
  const REPORTS = "its hook reports it at the agent's next stop";

  /**
   * @param {Object} [look] {colour, style} of a priority profile (285, decision 11).
   * @returns {Object|null} look when its colour is `#rrggbb` and its style one of LOOK_STYLES, else null.
   */
  const lookOf = (look) => (look && LOOK_COLOUR.test(look.colour) && LOOK_STYLES.includes(look.style) ? {colour: look.colour, style: look.style} : null);

  /**
   * @param {Object} rings {priority, look, isolation, probe, belt}, each optional: priority a queue priority
   * of requirement 285 (absolute, flexible, or the name of an own profile, which needs its look; anything else counts as
   * normal), look the profile's ring {colour, style} (305, decision 9), isolation an ISOLATIONS key (anything else
   * counts as unknown), probe the sandbox probe result its agent reports (283), belt the principal's belt of
   * requirement 311 as {id, label}.
   * @returns {Object} {priority, look, isolation, belt, tip}: priority a PRIORITIES key or "profile" for an own
   * profile; look lookOf() or null; belt the belt id or "" while none is known; tip the
   * three rings in words, such as "Priority: absolute · Isolation: sandbox (bubblewrap), probe blocked · Belt: Blue
   * (override)", the profile's own name for an own profile, the belt last.
   */
  function of(rings) {
    const given = rings || {};
    const look = lookOf(given.look);
    const own = look && typeof given.priority === "string" && given.priority && given.priority !== "normal" && !Object.hasOwn(PRIORITIES, given.priority) ? given.priority : "";
    const priority = Object.hasOwn(PRIORITIES, given.priority) ? given.priority : own ? "profile" : "normal";
    const isolation = Object.hasOwn(ISOLATIONS, given.isolation) ? given.isolation : "unknown";
    const belt = given.belt ? given.belt.id : "";
    const probe = given.probe ? `, probe ${given.probe}` : "";
    const words = [`Priority: ${own || priority}`, `Isolation: ${ISOLATIONS[isolation]}${probe}`, `Belt: ${given.belt ? given.belt.label : "not known yet"}`];
    return {priority, look: priority === "normal" ? null : look, isolation, belt, tip: words.join(" · ")};
  }

  /**
   * @param {Element} node an avatar, of any size.
   * @param {Object} rings the input of of().
   * @param {boolean} [named] false when the caller names the avatar itself, such as a deck token button.
   * @returns {Element} a span.avatar-rings around node, whose data-priority, data-ring-style with --ring-profile (a
   * profile's look), data-isolation, and data-belt the stylesheet draws as three flush rings in proportion to the avatar; named, its tip is its data-tip and its aria-label.
   */
  function wrap(node, rings, named = true) {
    const found = of(rings);
    const box = node.ownerDocument.createElement("span");
    box.className = "avatar-rings";
    box.setAttribute("data-priority", found.priority);
    if (found.look) {
      box.setAttribute("data-ring-style", found.look.style);
      box.style.setProperty("--ring-profile", found.look.colour);
    }
    box.setAttribute("data-isolation", found.isolation);
    if (found.belt) {
      box.setAttribute("data-belt", found.belt);
    }
    if (named) {
      box.setAttribute("role", "img");
      box.setAttribute("aria-label", found.tip);
      box.setAttribute("data-tip", found.tip);
    }
    box.append(node);
    return box;
  }

  /**
   * @param {string} isolation an ISOLATIONS key; anything else counts as unknown.
   * @param {string} [probe] the sandbox probe result its agent reports (283).
   * @returns {Object} {colour, level, raise} of ring 2 (359): its colour's name, the measured level with the probe,
   * such as "sandbox (bubblewrap), probe blocked", and what would raise it, the next colour up and what it needs, such
   * as "yellow needs an own VM or container"; green has none above it and grey waits for the agent's report.
   */
  function isolationWords(isolation, probe) {
    const known = Object.hasOwn(LEVELS, isolation) ? isolation : "unknown";
    const [colour, next] = LEVELS[known];
    const raise = next ? `${LEVELS[next][0]} needs ${NEEDS[next]}` : known === "unknown" ? REPORTS : `no level above ${colour}`;
    return {colour, level: `${ISOLATIONS[known]}${probe ? `, probe ${probe}` : ""}`, raise};
  }

  const points = (score) => (Number.isInteger(score) ? String(score) : score.toFixed(1));

  /**
   * @param {Object|null} held a state.belts entry (311): {belt, pool, score, override, partial, below, members, next,
   * above}, the last five the hub's standing of a scored entry; null while no belt is known.
   * @param {string[]} names the belts in their order, lowest first.
   * @returns {string} ring 3's tooltip (359): the belt, marked "(override)" or "(last known)", its place among the
   * belts, then by score the share of its pool at or above it and the points to the next belt, such as "Belt Brown, 7
   * of 9 · top 29 % of 14 agents · 1120 points, Red above 1400".
   */
  function beltTip(held, names) {
    if (!held) {
      return "Belt not known yet";
    }
    const mark = held.override ? " (override)" : held.partial ? " (last known)" : "";
    const words = [`Belt ${held.belt}${mark}, ${names.indexOf(held.belt) + 1} of ${names.length}`];
    if (!Number.isInteger(held.members)) {
      return [...words, "not ranked by score"].join(" · ");
    }
    const share = held.members > 1 ? `top ${Math.round((100 * (held.members - held.below)) / held.members)} % of ${held.members} ${held.pool}` : `alone among the ${held.pool}`;
    const next = held.next ? `, ${held.next} above ${points(held.above)}` : held.members > 1 ? ", the top belt" : "";
    return [...words, share, `${points(held.score)} points${next}`].join(" · ");
  }

  /**
   * @param {Object} facts one agent's {priority, isolation, belt}: priority {label, at, of, rank, ranks}, the label of
   * its profile, its place in the avatar cycle of `of` profiles (0 outside it) and in the agent order of ranks (0
   * while unranked); isolation {isolation, probe}; belt {held, names}, beltTip()'s input.
   * @returns {string[]} the tooltips of rings 1, 2 and 3 (359, decision 1): "Priority Absolute, profile 1 of 3 · rank 3
   * of 14", "Isolation orange: sandbox (bubblewrap); yellow needs an own VM or container" and beltTip().
   */
  function tips(facts) {
    const {label, at, of: count, rank, ranks} = facts.priority;
    const ring1 = [`Priority ${label}${at ? `, profile ${at} of ${count}` : ""}`, rank ? `rank ${rank} of ${ranks}` : "not ranked"].join(" · ");
    const words = isolationWords(facts.isolation.isolation, facts.isolation.probe);
    return [ring1, `Isolation ${words.colour}: ${words.level}; ${words.raise}`, beltTip(facts.belt.held, facts.belt.names)];
  }

  /**
   * @param {Element} box a wrap()ped avatar, the agent dialog's (359).
   * @param {string[]} words the tooltips of rings 1, 2 and 3, tips()'s.
   * @param {string} agent the agent the rings belong to.
   * @returns {Element} box with one span.ring-hit per ring before its avatar, outermost first, each carrying
   * data-avatar-ring (its RINGS name), data-ring-agent and its tooltip as data-tip, hidden from assistive technology,
   * which reads all three in the box's own name; the stylesheet makes each a disc out to its ring's outer edge, so the
   * inner discs and the avatar above it leave each ring its own drawn band to hover and right-click.
   */
  function hits(box, words, agent) {
    const made = RINGS.map((ring, at) => {
      const node = box.ownerDocument.createElement("span");
      node.className = "ring-hit";
      node.setAttribute("data-avatar-ring", ring);
      node.setAttribute("data-ring-agent", agent);
      node.setAttribute("data-tip", words[at]);
      node.setAttribute("aria-hidden", "true");
      return node;
    });
    box.prepend(...made.reverse());
    return box;
  }

  return {PRIORITIES, ISOLATIONS, LOOK_STYLES, RINGS, of, wrap, isolationWords, beltTip, tips, hits};
})();
if (typeof module === "object" && module.exports) {
  module.exports = AvatarRings;
}
