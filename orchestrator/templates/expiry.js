const Expiry = (() => {
  "use strict";
  const WORD = "expired";
  const CARD_KINDS = [WORD, "approval_expired"];

  /**
   * @param {*} item a Match card, a request of Waits on Operator or the record a Stream entry shows.
   * @returns {boolean} whether the hub marks it expired: a card blocked as expired or approval_expired, a request of
   * the kind expired, a record of the status expired. An item without such a mark is not expired, also one whose
   * expires time has passed (a dialog open in Claude) and one that is no object at all.
   */
  function expired(item) {
    if (item === null || typeof item !== "object") {
      return false;
    }
    return CARD_KINDS.includes(item.blocked_kind) || item.request === WORD || item.status === WORD;
  }

  /**
   * @param {boolean} hide whether the Everywhere entry Expired hides the expired items.
   * @param {*} item an item as expired() takes it.
   * @returns {boolean} whether it shows: every item while hide is off, else every item expired() does not mark.
   */
  const shown = (hide, item) => !hide || !expired(item);

  /**
   * @param {*} raw a stored choice.
   * @returns {boolean} true only for a stored true; anything else, nothing stored included, shows the expired items.
   */
  const valid = (raw) => raw === true;

  /**
   * @param {number} count how many expired items the entry hides now.
   * @returns {string} the entry's switch, such as "Expired: 3 hidden".
   */
  const label = (count) => `Expired: ${count} hidden`;

  return {expired, shown, valid, label};
})();
if (typeof module === "object" && module.exports) {
  module.exports = Expiry;
}
