const AvatarBadge = (() => {
  "use strict";
  const SIZES = {small: 26, stamp: 40, big: 52};
  const CONTEXTS = {detail: "detail", column: "column", stamp: "stamp"};
  const PLACES = {shield: "shield", column: "column", stamp: "stamp", overlay: "overlay", none: "none"};

  /**
   * @param {string} context a CONTEXTS value, "" for an avatar shown without one.
   * @param {boolean} big whether the avatar is the big one.
   * @param {number} [px] the size in px a view's stylesheet renders the avatar at, given only where it sets one apart
   * from SIZES.
   * @returns {number} the size the avatar renders at: px when given, else SIZES.stamp for a stamp, SIZES.big for a big
   * avatar and SIZES.small for any other.
   */
  function sizeOf(context, big, px) {
    if (Number.isFinite(px)) {
      return px;
    }
    if (context === CONTEXTS.stamp) {
      return SIZES.stamp;
    }
    return big ? SIZES.big : SIZES.small;
  }

  /**
   * @param {string} context a CONTEXTS value, "" for an avatar shown without one.
   * @param {number} px the size the avatar renders at, sizeOf().
   * @returns {string} where its rank badge goes (312), a PLACES value: its own column beside the avatar in the agent
   * priority list; none for an avatar of SIZES.small or less, whose tooltip names the rank instead; the shield on the
   * agent detail's avatar; the overlay at the bottom right of a stamp or of any other avatar above SIZES.small.
   */
  function place(context, px) {
    if (context === CONTEXTS.column) {
      return PLACES.column;
    }
    if (px <= SIZES.small) {
      return PLACES.none;
    }
    if (context === CONTEXTS.detail) {
      return PLACES.shield;
    }
    return context === CONTEXTS.stamp ? PLACES.stamp : PLACES.overlay;
  }

  /**
   * @param {Element} root the element whose custom properties hand SIZES to the stylesheets, the document's root.
   * @returns {Element} root with --avatar-small, --avatar-stamp and --avatar-big set in px through the CSSOM, which the
   * nonce CSP allows unlike a style attribute.
   */
  function publish(root) {
    for (const [name, px] of Object.entries(SIZES)) {
      root.style.setProperty(`--avatar-${name}`, `${px}px`);
    }
    return root;
  }

  return {SIZES, CONTEXTS, PLACES, sizeOf, place, publish};
})();
if (typeof module === "object" && module.exports) {
  module.exports = AvatarBadge;
}
