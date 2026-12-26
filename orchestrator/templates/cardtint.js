const CardTint = (() => {
  "use strict";
  const PALETTE = [0, 30, 60, 90, 120, 150, 180, 210, 240, 270, 300, 330];
  const SOURCE_HUES = {agents: 210, prs: 270, issues: 150, artifacts: 30};
  const KIND_HUES = {hotfix: 0, rule: 60, task: 90, commit: 120, queue: 180, decision: 240, ask: 300, command: 330};
  const POLES = [["owner", "Owner"], ["repository", "Repository"], ["worktree", "Worktree"], ["branch", "Branch"]];
  const TYPE_POLES = {pr: ["owner", "repository"], issue: ["owner", "repository"], queue: ["worktree", "branch"]};
  const NONE = "transparent";

  /**
   * @param {string} name any name: an owner, a repository, a worktree path or a branch.
   * @returns {number} its hue out of PALETTE, picked by the FNV-1a hash of the name, so the same name always gets the
   * same hue on every card and in every browser.
   */
  function hueOf(name) {
    let hash = 0x811c9dc5;
    for (const char of String(name)) {
      hash = Math.imul(hash ^ char.codePointAt(0), 0x01000193) >>> 0;
    }
    return PALETTE[hash % PALETTE.length];
  }

  /**
   * @param {string} source a source key of the filter: agents, prs, issues, artifacts or another.
   * @returns {number} its hue: the fixed one of SOURCE_HUES, hueOf() for any other source.
   */
  const sourceHue = (source) => (Object.hasOwn(SOURCE_HUES, source) ? SOURCE_HUES[source] : hueOf(source));

  /**
   * @param {string} kind a kind key: command, hotfix, queue, task, the Match kinds or another.
   * @returns {number} its hue: the fixed one of KIND_HUES, hueOf() for any other kind.
   */
  const kindHue = (kind) => (Object.hasOwn(KIND_HUES, kind) ? KIND_HUES[kind] : hueOf(kind));

  /**
   * @param {string} repo a repository as an absolute path (/…/github.com/owner/name) or a slug owner/name.
   * @returns {Object} {owner, repository}: the owner segment and owner/name, so a local checkout and its GitHub
   * card share both hues; owner "" for a bare name.
   */
  function repoParts(repo) {
    const parts = String(repo).replace(/\.git$/u, "").split("/").filter(Boolean);
    if (parts.length < 2) {
      return {owner: "", repository: parts.join("/")};
    }
    return {owner: parts[parts.length - 2], repository: parts.slice(-2).join("/")};
  }

  /**
   * @param {string} type the card type: pr, issue, queue, or any other kind.
   * @returns {string[]} the poles the type has: owner and repository for a PR or an issue, worktree and branch for a
   * queue job, all four for every other card.
   */
  const polesOf = (type) => (Object.hasOwn(TYPE_POLES, type) ? TYPE_POLES[type] : POLES.map(([pole]) => pole));

  /**
   * @param {number} hue a pole's hue.
   * @returns {string} its colour, the muted tint of the theme at the pole strength the theme tokens set.
   */
  const poleColour = (hue) => `hsl(${hue} var(--tint-s) var(--tint-l) / var(--pole-a))`;

  /**
   * @param {Object} look {source, sourceWord, kind, kindWord, type, repo, worktree, branch}: the card's source key and
   * its words, its kind key ("" for none) and its words, the type that picks its poles, and its place, "" where
   * unknown.
   * @returns {Object} {source, kind, poles, vars, tip}: poles lists {pole, word, value, hue} for each pole the type has
   * and the place knows; vars holds the custom properties the stylesheet reads (the source and kind hues, the kind
   * hue falling back to the source hue, and one colour per pole, transparent for a missing one); tip names the
   * source, the kind and every known place value, so colour is never the only signal.
   */
  function tintOf(look) {
    const place = {...repoParts(look.repo), worktree: look.worktree, branch: look.branch};
    const allowed = polesOf(look.type);
    const poles = POLES.filter(([pole]) => allowed.includes(pole) && place[pole]).map(([pole, word]) => ({pole, word, value: place[pole], hue: hueOf(place[pole])}));
    const source = sourceHue(look.source);
    const vars = {"--tint-source-hue": String(source), "--tint-kind-hue": String(look.kind ? kindHue(look.kind) : source)};
    POLES.forEach(([pole]) => {
      const shown = poles.find((one) => one.pole === pole);
      vars[`--pole-${pole}`] = shown ? poleColour(shown.hue) : NONE;
    });
    const words = [["Source", look.sourceWord], ["Kind", look.kindWord], ...POLES.map(([pole, word]) => [word, place[pole]])].filter(([, value]) => value);
    return {source: look.source, kind: look.kind, poles, vars, tip: words.map(([label, value]) => `${label}: ${value}`).join(" · ")};
  }

  /**
   * @param {number} hue a hue in degrees.
   * @param {number} saturation in percent.
   * @param {number} lightness in percent.
   * @returns {number[]} its sRGB channels, 0 to 255.
   */
  function hslRgb(hue, saturation, lightness) {
    const s = saturation / 100;
    const l = lightness / 100;
    const chroma = s * Math.min(l, 1 - l);
    const channel = (n) => {
      const k = (n + hue / 30) % 12;
      return 255 * (l - chroma * Math.max(-1, Math.min(k - 3, 9 - k, 1)));
    };
    return [channel(0), channel(8), channel(4)];
  }

  /**
   * @param {number} base the hue of the base tint under the spot.
   * @param {number} pole the hue of the pole at full strength on the spot.
   * @param {Object} tokens one theme of Ambience.THEMES: panel, text, muted, tint-s, tint-l, tint-a and pole-a.
   * @param {Object} colours Ambience, for hex(), mix() and contrast().
   * @returns {Object} {text, muted}: the WCAG contrast of the text and the muted text on the deepest spot of a tinted
   * card, the panel under the base tint and a pole at its corner.
   */
  function contrastOf(base, pole, tokens, colours) {
    const [saturation, lightness] = [parseFloat(tokens["tint-s"]), parseFloat(tokens["tint-l"])];
    const tinted = colours.mix(colours.hex(tokens.panel), hslRgb(base, saturation, lightness), Number(tokens["tint-a"]));
    const spot = colours.mix(tinted, hslRgb(pole, saturation, lightness), Number(tokens["pole-a"]));
    return {text: colours.contrast(colours.hex(tokens.text), spot), muted: colours.contrast(colours.hex(tokens.muted), spot)};
  }

  return {PALETTE, SOURCE_HUES, KIND_HUES, POLES, hueOf, sourceHue, kindHue, repoParts, polesOf, tintOf, hslRgb, contrastOf};
})();
if (typeof module === "object" && module.exports) {
  module.exports = CardTint;
}
