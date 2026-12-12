const Rank = (() => {
  "use strict";
  const {position, chart} = typeof Organigram === "object" ? Organigram : require("./organigram.js");
  const LIBRARY = "/vendor/agent-rank-insignia.mjs";
  const OPERATOR = "Operator";
  const UNASSIGNED = "Unassigned";
  const FORMAT = {base: 36, theme: "legible"};
  const SHAPES = {avatar: "rounded", detail: "shield"};
  const TIERS = ["chair", "staff", "line"];
  const TIER_LEVELS = {chair: [2], staff: [3, 4], line: [5, 6, 7], none: [9, 10, 11]};
  const LEVEL = {operator: 1, subagent: 15, unknown: 26};
  const COLOURS = {operator: "#4a1d6e", chair: "#7f1d1d", staff: "#1e3a5f", none: "#6b7280"};
  const PALETTE = ["#0072b2", "#d55e00", "#009e73", "#cc79a7", "#e69f00", "#56b4e9", "#8c6d1f"];
  const TITLE = /aria-label="([^"]*)"/;
  const QUIET_TITLE = /\s*<title>[^<]*<\/title>/;
  const QUIET_NAME = / role="img" aria-label="[^"]*"/;
  const loaded = {library: null};

  const byName = (a, b) => a.localeCompare(b, "en");

  function holdings(claims) {
    const held = new Map();
    for (const claim of claims.filter((entry) => entry.agent)) {
      held.set(claim.agent, [...(held.get(claim.agent) || []), claim]);
    }
    return held;
  }

  function tierOf(own) {
    const positions = own.map(position);
    return TIERS.find((tier) => positions.includes(tier)) || "none";
  }

  function placeIn(order, name) {
    const at = order.indexOf(name);
    return at < 0 ? Infinity : at;
  }

  function peers(tier, agent, order, held) {
    const holders = [...held.keys()].filter((name) => tierOf(held.get(name)) === tier);
    const free = order.filter((name) => !held.has(name) && name !== OPERATOR && name !== UNASSIGNED);
    const names = [...new Set([...(tier === "none" ? free : holders), agent])];
    return names.sort((a, b) => placeIn(order, a) - placeIn(order, b) || byName(a, b));
  }

  function levelOf(tier, agent, order, held) {
    const levels = TIER_LEVELS[tier];
    return levels[Math.min(peers(tier, agent, order, held).indexOf(agent), levels.length - 1)];
  }

  function numberOf(agent, order, held) {
    const at = order.indexOf(agent);
    if (at >= 0) {
      return at + 1;
    }
    const late = [...new Set([...[...held.keys()].filter((name) => !order.includes(name)).sort(byName), agent])];
    return order.length + 1 + late.indexOf(agent);
  }

  function hash(text) {
    let value = 0x811c9dc5;
    for (const char of text) {
      value = Math.imul(value ^ char.codePointAt(0), 0x01000193) >>> 0;
    }
    return value;
  }

  /**
   * @param claims - the council claims.
   * @returns a Map from each line office to its domain's colour: the domains are the organigram's line units (each
   * dimension, then the presidents) and each takes the palette slot its name hashes to, the next free slot when an
   * earlier domain holds it.
   */
  function domainColours(claims) {
    const used = new Set();
    const colours = new Map();
    for (const unit of chart(claims).units) {
      const start = hash(unit.label) % PALETTE.length;
      const free = PALETTE.map((_, step) => (start + step) % PALETTE.length).find((slot) => !used.has(slot));
      const slot = free === undefined ? start : free;
      used.add(slot);
      unit.positions.forEach((claim) => colours.set(claim.office, PALETTE[slot]));
    }
    return colours;
  }

  function colourOf(tier, own, claims) {
    if (tier !== "line") {
      return COLOURS[tier];
    }
    const offices = new Set(own.map((claim) => claim.office));
    return [...domainColours(claims)].find(([office]) => offices.has(office))[1];
  }

  function standing(claims, order, agent) {
    if (agent === OPERATOR) {
      return {level: LEVEL.operator, number: 0, colour: COLOURS.operator};
    }
    const held = holdings(claims);
    const number = numberOf(agent, order, held);
    if (!agent || agent === UNASSIGNED) {
      return {level: LEVEL.unknown, number, colour: COLOURS.none};
    }
    const own = held.get(agent) || [];
    const tier = tierOf(own);
    return {level: levelOf(tier, agent, order, held), number, colour: colourOf(tier, own, claims)};
  }

  /**
   * @param input - {claims, order, agent, parent}: claims the council claims, each with its holder as agent; order the
   * operator's agent order, state.agent_order; agent the agent's name; parent the parent agent's name of a subagent,
   * "" for an agent.
   * @returns {level, number, colour}: level the rank level of the agent's highest organigram tier, picked inside the
   * tier by the agent order; number its 1-based place in the order (0 for the operator, after the ordered agents for
   * one outside it); colour its badge fill. A subagent takes level 15 with its parent's number and colour.
   */
  function place(input) {
    const {claims, order, agent, parent} = input;
    return parent ? {...standing(claims, order, parent), level: LEVEL.subagent} : standing(claims, order, agent);
  }

  /**
   * @param top - the highest rank number among the agents that exist, a non-negative integer.
   * @returns the digits every label shows (312, decision 2): max(1, ceil(log36(top + 1))), counted exactly as the
   * length of top written in base 36, so up to 35 agents show one digit and up to 1295 two.
   */
  function digits(top) {
    if (!Number.isInteger(top) || top < 0) {
      throw new RangeError("top must be a non-negative integer.");
    }
    return top.toString(FORMAT.base).length;
  }

  const labelDigits = (rank, top) => digits(Math.max(top, rank.number));

  /**
   * @param rank - a place() result, {level, number, colour}.
   * @param shape - the badge shape: SHAPES.avatar on or beside an avatar, SHAPES.detail in the agent detail view; empty
   * for SHAPES.avatar.
   * @param top - digits()'s input; a rank above it counts as the top, so its label always fits.
   * @returns the library's renderRankBadge options: base-36 digits() wide, the legible theme, no flavor.
   */
  function options(rank, shape, top) {
    return {...FORMAT, digits: labelDigits(rank, top), level: rank.level, priority: rank.number, color: rank.colour, shape: shape || SHAPES.avatar};
  }

  /**
   * @param lib - the loaded rank library module, library()'s value.
   * @param rank - a place() result.
   * @param shape - the badge shape, as for options().
   * @param top - the highest rank number among the agents that exist, as for options().
   * @returns the badge as a standalone SVG string.
   */
  function badge(lib, rank, shape, top) {
    return lib.renderRankBadge(options(rank, shape, top));
  }

  /**
   * @param lib - the loaded rank library module.
   * @param rank - a place() result.
   * @param top - as for badge().
   * @returns the badge's own title, such as "Level 5, Colonel, priority 1, displayed as 1 in base 36": its level name
   * and its label, the tooltip of the badge or of an avatar too small to wear one.
   */
  function title(lib, rank, top) {
    return TITLE.exec(badge(lib, rank, SHAPES.avatar, top))[1];
  }

  /**
   * @param lib - the loaded rank library module.
   * @param input - place()'s input.
   * @param top - as for badge().
   * @returns {level, number, label, colour, title}: place()'s value with label the number as the badge shows it and
   * title() of it.
   */
  function of(lib, input, top) {
    const found = place(input);
    const label = lib.formatRankPriority({priority: found.number, digits: labelDigits(found, top), base: FORMAT.base});
    return {...found, label, title: title(lib, found, top)};
  }

  /**
   * @param svg - a badge() string.
   * @returns {svg, title}: svg without its title element, role and aria-label, hidden from assistive technology so it
   * shows no native tooltip, and title the text they held, for the quiet tooltip and aria-label of its holder.
   */
  function quiet(svg) {
    return {svg: svg.replace(QUIET_TITLE, "").replace(QUIET_NAME, ' aria-hidden="true" focusable="false"'), title: TITLE.exec(svg)[1]};
  }

  /**
   * @returns a promise of the vendored rank library module, imported once from the hub itself.
   */
  function library() {
    loaded.library = loaded.library || import(LIBRARY);
    return loaded.library;
  }

  return {OPERATOR, UNASSIGNED, SHAPES, COLOURS, PALETTE, place, digits, badge, title, of, quiet, library};
})();
if (typeof module === "object" && module.exports) {
  module.exports = Rank;
}
