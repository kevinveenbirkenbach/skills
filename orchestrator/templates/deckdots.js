const DeckDots = (() => {
  "use strict";
  const SIDE = 24;
  const GLIDE_MS = 600;
  const WRAP_MS = 900;
  const RINGS = {accept: "accepted", reject: "rejected", drop: "rejected"};

  /**
   * @param {Object} card a Match card.
   * @param {function(Object): string} kindName the shown kind of a card, such as "Commit".
   * @returns {string} its title, agent and kind, then why it is blocked.
   */
  const labelOf = (card, kindName) => `${card.title} · ${card.agent || "-"} · ${kindName(card)}${card.blocked ? `: ${card.blocked}` : ""}`;

  /**
   * @param {Object[]} deal the dealt undecided cards in their stable deck order.
   * @param {string[]} rotation the shown deck from the front on: card ids and the release card's id.
   * @param {Object[]} done the decided cards as {card, verdict} in the order they were decided.
   * @param {function(Object): string} kindName the shown kind of a card, such as "Commit".
   * @param {string} release the release card's id.
   * @param {number} decisions how many decisions the release card holds, named in its token's label.
   * @param {number} most how many tokens a side keeps, Infinity for every one.
   * @returns {Object} {done, current, coming, counts, tip} of the deck strip (297): done the last most decided cards as
   * tokens, leftmost first; current the token of the front card or of the release card, null for an empty deck; coming
   * the next most tokens of the rotation in order, the release card among them as a key token; counts {accepted,
   * rejected, skipped, coming}, skipped the cards that went behind the release card; tip those counts in words, the
   * strip's only numbers. A token is {id, agent, kind, ring, key, current, blocked, turn, label}: ring accepted,
   * rejected or open, key true for the release card, turn its place in rotation (0 in front, -1 for a decided card).
   */
  function strip(deal, rotation, done, kindName, release, decisions, most) {
    const byId = new Map(deal.map((card) => [card.id, card]));
    const keyToken = (turn) => ({id: release, agent: "", kind: "", ring: "open", key: true, current: turn === 0, blocked: false, turn,
      label: `Release card: ${decisions === 1 ? "1 decision waits" : `${decisions} decisions wait`} for the release`});
    const cardToken = (card, turn, ring) => ({id: card.id, agent: card.agent || "", kind: card.kind, ring, key: false, current: turn === 0, blocked: Boolean(card.blocked || card.stale), turn,
      label: labelOf(card, kindName)});
    const shown = rotation.map((id, turn) => (id === release ? keyToken(turn) : byId.has(id) ? cardToken(byId.get(id), turn, "open") : null)).filter(Boolean);
    const decided = done.map(({card, verdict}) => ({...cardToken(card, -1, RINGS[verdict] || "open"), label: `${RINGS[verdict] === "accepted" ? "Accepted" : "Rejected"}: ${labelOf(card, kindName)}`}));
    const at = rotation.indexOf(release);
    const skipped = at > 0 ? shown.filter((token) => token.turn > at).length : 0;
    const counts = {accepted: decided.filter((token) => token.ring === "accepted").length, rejected: decided.filter((token) => token.ring === "rejected").length, skipped,
      coming: Math.max(0, shown.filter((token) => !token.key && token.turn > 0).length - skipped)};
    const tip = [`${counts.accepted} accepted`, `${counts.rejected} rejected`, `${counts.skipped} skipped`, `${counts.coming} coming`].join(" · ");
    return {done: decided.slice(-most), current: shown.length && shown[0].turn === 0 ? shown[0] : null, coming: shown.filter((token) => token.turn > 0).slice(0, most), counts, tip};
  }

  /**
   * @param {Object|undefined} was {x, current} of the token before the redraw: its centre x and whether it was the
   * current token; undefined for a token new to the strip.
   * @param {Object} now {x, current} of the token after the redraw.
   * @param {number} left the strip's left edge.
   * @param {number} right the strip's right edge.
   * @returns {Object|null} {frames, duration} of its glide: a new token fades in; the current token that went to the
   * right of the new current one wrapped around the deck (a skipped card), so it leaves past the left edge and fades
   * in from past the right edge into its place behind the key token; any other token slides from its old place; null
   * for one that stays.
   */
  function glide(was, now, left, right) {
    if (was === undefined) {
      return {frames: [{opacity: 0, transform: "scale(0.6)"}, {opacity: 1, transform: "none"}], duration: GLIDE_MS};
    }
    const to = now.x;
    const shift = was.x - to;
    if (Math.abs(shift) < 1) {
      return null;
    }
    if (was.current && !now.current && shift < 0) {
      return {frames: [{opacity: 1, transform: `translateX(${Math.round(shift)}px)`}, {opacity: 0, transform: `translateX(${Math.round(left - to - 40)}px)`, offset: 0.45},
        {opacity: 0, transform: `translateX(${Math.round(right - to + 40)}px)`, offset: 0.55}, {opacity: 1, transform: "none"}], duration: WRAP_MS};
    }
    return {frames: [{transform: `translateX(${Math.round(shift)}px)`}, {transform: "none"}], duration: GLIDE_MS};
  }

  /**
   * @param {number} x the centre x a token had before it left the strip.
   * @param {number} left the strip's left edge.
   * @returns {Object} {frames, duration} of its exit: from its old place it slides past the left edge and fades out.
   */
  const exit = (x, left) => ({frames: [{opacity: 1, transform: "none"}, {opacity: 0, transform: `translateX(${Math.round(left - x - 40)}px)`}], duration: GLIDE_MS});

  return {SIDE, GLIDE_MS, WRAP_MS, strip, glide, exit};
})();
if (typeof module === "object" && module.exports) {
  module.exports = DeckDots;
}
