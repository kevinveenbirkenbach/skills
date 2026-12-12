const AvatarRings = (() => {
  "use strict";
  const PRIORITIES = {normal: "normal", absolute: "absolute", flexible: "flexible"};
  const ISOLATIONS = {
    none: "none", partly: "partly guarded, one free path reaches the host", sandbox: "sandbox (bubblewrap)", vm: "own VM or container",
    external: "external", unknown: "not reported",
  };
  const VERDICTS = {accepted: "Accepted", rejected: "Rejected", open: "Open"};
  const LOOK_COLOUR = /^#[0-9a-f]{6}$/;
  const LOOK_STYLES = ["solid", "dashed", "dotted"];

  /**
   * @param {Object} [look] {colour, style} of a priority profile (285, decision 11).
   * @returns {Object|null} look when its colour is `#rrggbb` and its style one of LOOK_STYLES, else null.
   */
  const lookOf = (look) => (look && LOOK_COLOUR.test(look.colour) && LOOK_STYLES.includes(look.style) ? {colour: look.colour, style: look.style} : null);

  /**
   * @param {Object} rings {priority, look, isolation, probe, belt, verdict}, each optional: priority a queue priority
   * of requirement 285 (absolute, flexible, or the name of an own profile, which needs its look; anything else counts as
   * normal), look the profile's ring {colour, style} (305, decision 9), isolation an ISOLATIONS key (anything else
   * counts as unknown), probe the sandbox probe result its agent reports (283), belt the principal's belt of
   * requirement 311 as {id, label}, verdict accepted, rejected or open for a deck token.
   * @returns {Object} {priority, look, isolation, belt, verdict, tip}: priority a PRIORITIES key or "profile" for an own
   * profile; look lookOf() or null; belt the belt id or "" while none is known; verdict a VERDICTS key or ""; tip the
   * three rings in words, such as "Priority: absolute · Isolation: sandbox (bubblewrap), probe blocked · Belt: Blue
   * (override)", the profile's own name for an own profile, the verdict leading and the belt last.
   */
  function of(rings) {
    const given = rings || {};
    const look = lookOf(given.look);
    const own = look && typeof given.priority === "string" && given.priority && given.priority !== "normal" && !Object.hasOwn(PRIORITIES, given.priority) ? given.priority : "";
    const priority = Object.hasOwn(PRIORITIES, given.priority) ? given.priority : own ? "profile" : "normal";
    const isolation = Object.hasOwn(ISOLATIONS, given.isolation) ? given.isolation : "unknown";
    const belt = given.belt ? given.belt.id : "";
    const verdict = Object.hasOwn(VERDICTS, given.verdict) ? given.verdict : "";
    const probe = given.probe ? `, probe ${given.probe}` : "";
    const words = [...(verdict ? [VERDICTS[verdict]] : []), `Priority: ${own || priority}`, `Isolation: ${ISOLATIONS[isolation]}${probe}`, `Belt: ${given.belt ? given.belt.label : "not known yet"}`];
    return {priority, look: priority === "normal" ? null : look, isolation, belt, verdict, tip: words.join(" · ")};
  }

  /**
   * @param {Element} node an avatar, of any size.
   * @param {Object} rings the input of of().
   * @param {boolean} [named] false when the caller names the avatar itself, such as a deck token button.
   * @returns {Element} a span.avatar-rings around node, whose data-priority, data-ring-style with --ring-profile (a
   * profile's look), data-isolation, data-belt and data-verdict the stylesheet draws as three flush rings and a verdict
   * dot in proportion to the avatar; named, its tip is its data-tip and its aria-label.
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
    if (found.verdict) {
      box.setAttribute("data-verdict", found.verdict);
    }
    if (named) {
      box.setAttribute("role", "img");
      box.setAttribute("aria-label", found.tip);
      box.setAttribute("data-tip", found.tip);
    }
    box.append(node);
    return box;
  }

  return {PRIORITIES, ISOLATIONS, VERDICTS, LOOK_STYLES, of, wrap};
})();
if (typeof module === "object" && module.exports) {
  module.exports = AvatarRings;
}
