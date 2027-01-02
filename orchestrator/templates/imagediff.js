const ImageDiff = (() => {
  "use strict";
  const NOTE = /^binary (added|deleted|changed), ([0-9]+) bytes, sha256 ([0-9a-f]{64})$/;
  const SIDES = ["old", "new"];
  const LABELS = {old: "Before", new: "After"};
  const VIEWS = ["pair", "swipe", "overlay"];
  const START = {view: "pair", at: 50};
  const STILL_EDGE = 1600;

  /**
   * @param {Object} file a diff entry {path, status, note}.
   * @returns {boolean} whether the hub may hold pictures of it: an opaque file, or an SVG that ships as text.
   */
  const asks = (file) => file.status === "B" || (!file.note && /\.svg$/i.test(file.path));

  /**
   * @param {Object} file a diff entry.
   * @returns {Object|null} {side, bytes, sha256} its signed note names of an opaque file; null for any other.
   */
  function signedSide(file) {
    const found = file.status === "B" ? NOTE.exec(file.note || "") : null;
    return found && {side: found[1] === "deleted" ? "old" : "new", bytes: Number(found[2]), sha256: found[3]};
  }

  /**
   * @param {Object} source {kind, id} of the review or ask the pictures belong to.
   * @param {string} oid the blob id of one side, "" for the list of all.
   * @returns {string} the route.
   */
  const route = (source, oid) => `/api/diffs/${source.kind}/${source.id}/images${oid ? `/${oid}` : ""}`;

  /**
   * @param {Object} source as route() takes it.
   * @param {Object} file a diff entry.
   * @param {Object} sides {old, new} the hub listed for it.
   * @returns {Object[]} one {side, label, covered, bytes, sha256, oid, reason, picture} per side that exists, old first.
   * sha256 is the one the signed note names for the side it names, whatever the hub says, else the hub's, "" where it
   * has none. picture is what pictureFrame() draws, null beside the reason why there is none. covered says whether the
   * signature covers the side.
   */
  function drawn(source, file, sides) {
    const signed = signedSide(file);
    return SIDES.filter((side) => sides[side]).map((side) => {
      const found = sides[side];
      const sha256 = signed && signed.side === side ? signed.sha256 : found.sha256 || "";
      const picture = found.reason ? null : {src: route(source, found.oid), sha256, type: found.type, text: `${LABELS[side]}: ${file.path}`, width: found.width, height: found.height, moving: found.moving};
      return {side, label: LABELS[side], covered: !signed || signed.side === side, bytes: found.bytes, sha256, oid: found.oid, reason: found.reason || "", picture};
    });
  }

  /**
   * @param {Object[]} shown drawn() of a file.
   * @returns {boolean} whether both sides are pictures, so they can be laid over each other.
   */
  const comparable = (shown) => shown.length === 2 && shown.every((one) => one.picture);

  /**
   * @param {number} width what the browser says of a picture that moves.
   * @param {number} height the same.
   * @returns {number[]} the size its still image is drawn in, at most STILL_EDGE on the longer edge, as an SVG may name any.
   */
  function stillSize(width, height) {
    const share = Math.min(1, STILL_EDGE / Math.max(width, height, 1));
    return [width, height].map((edge) => Math.max(1, Math.round(edge * share)));
  }

  /**
   * @param {Map} views the view per file, changed in place.
   * @param {string} key the file.
   * @param {Object} change {view} of VIEWS or {at}, how far the control stands, 0 to 100.
   * @returns {Object} the {view, at} of the file, START before the first change.
   */
  function changed(views, key, change) {
    views.set(key, {...START, ...views.get(key), ...change});
    return views.get(key);
  }

  return {VIEWS, LABELS, asks, signedSide, route, drawn, comparable, stillSize, changed};
})();
if (typeof module === "object" && module.exports) {
  module.exports = ImageDiff;
}
