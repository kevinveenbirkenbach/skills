const AvatarBadge = (() => {
  "use strict";
  const SIZES = {small: 26, stamp: 40, big: 52};
  const CONTEXTS = {detail: "detail", column: "column", stamp: "stamp"};
  const PLACES = {plate: "plate", stroke: "stroke", column: "column"};
  const PLATE = {width: 1.1, height: 0.3, top: 1};
  const PLATE_MIN = 8;
  const CHIP = SIZES.small - 1;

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
   * @returns {string} where its rank goes (342), a PLACES value: its own column beside the avatar in the agent priority
   * list; the plate under the circle for an avatar of SIZES.small or more; the stroke below the circle for a smaller
   * one, whose tooltip names the rank.
   */
  function place(context, px) {
    if (context === CONTEXTS.column) {
      return PLACES.column;
    }
    return px >= SIZES.small ? PLACES.plate : PLACES.stroke;
  }

  /**
   * @param {number} diameter the circle's diameter in px.
   * @returns {Object} {maxWidth, height, top} of its rank plate in px, to 0.01: at most PLATE.width times the diameter wide,
   * as high as the three rings (358), PLATE.height times the diameter but at least PLATE_MIN px, its top edge on the
   * circle's bottom edge; centred on the circle.
   */
  function plate(diameter) {
    const px = (share) => Math.round(diameter * share * 100) / 100;
    return {maxWidth: px(PLATE.width), height: Math.max(PLATE_MIN, px(PLATE.height)), top: px(PLATE.top)};
  }

  /**
   * @param {Element} root the element whose custom properties hand SIZES and PLATE to the stylesheets, the document's
   * root.
   * @returns {Element} root with --avatar-small, --avatar-stamp, --avatar-big and --plate-min set in px and --plate-width,
   * --plate-height and --plate-top set as shares of the circle's diameter, through the CSSOM, which the nonce CSP
   * allows unlike a style attribute.
   */
  function publish(root) {
    for (const [name, px] of Object.entries(SIZES)) {
      root.style.setProperty(`--avatar-${name}`, `${px}px`);
    }
    for (const [name, share] of Object.entries(PLATE)) {
      root.style.setProperty(`--plate-${name}`, String(share));
    }
    root.style.setProperty("--plate-min", `${PLATE_MIN}px`);
    return root;
  }

  return {SIZES, CHIP, CONTEXTS, PLACES, PLATE, PLATE_MIN, sizeOf, place, plate, publish};
})();
if (typeof module === "object" && module.exports) {
  module.exports = AvatarBadge;
}
