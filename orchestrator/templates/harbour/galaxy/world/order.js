const HarbourGalaxyOrder = (() => {
  "use strict";
  const ROUTE = "/api/galaxy/order";
  const SIGN_ROUTE = "/api/galaxy/order/sign";
  const LABEL = "Build order";
  const MAX = {title: 120, intent: 2000};

  const clean = (value) => (typeof value === "string" ? value.trim() : "");
  const length = (value) => [...value].length;

  /**
   * @param {string} title what the one-line title field holds.
   * @param {string} intent what the intent field holds.
   * @returns {string} why the order cannot be sent yet, "" when it can: a trimmed title of 1 to MAX.title and a trimmed
   * intent of 1 to MAX.intent characters, counted as the hub counts them; until both hold, accept stays off (401).
   */
  function blocked(title, intent) {
    const [head, body] = [clean(title), clean(intent)];
    if (!head) {
      return "A build order needs a title.";
    }
    if (length(head) > MAX.title) {
      return `A title holds at most ${MAX.title} characters.`;
    }
    if (!body) {
      return "A build order needs its intent.";
    }
    return length(body) > MAX.intent ? `The intent holds at most ${MAX.intent} characters.` : "";
  }

  /**
   * @param {string} planet the planet's id.
   * @param {string} title the title typed or spoken.
   * @param {string} intent the few sentences of intent.
   * @returns {Object} the order {planet, title, intent}, trimmed: the fields the passkey signs and the hub registers.
   */
  const request = (planet, title, intent) => ({planet, title: clean(title), intent: clean(intent)});

  /**
   * @param {Object} order request()'s order.
   * @param {Object} hub {signedProof, items, sendJson}: the page's signedProof(), SignItems.items and sendJson().
   * @returns {Promise<Object>} {ok, task, error}: the order signed with the passkey over the item the page computed
   * from what it showed, then sent with its proof; ok with the requirement task the hub registered; else error the
   * hub's text for the card (400, 403, 404, 409 and any other refusal alike), null when no signature was given, which
   * signedProof() already told.
   */
  async function submit(order, hub) {
    const signed = await hub.signedProof(SIGN_ROUTE, order, LABEL, undefined, [hub.items.order(order.planet, order.title, order.intent)]);
    if (!signed) {
      return {ok: false, task: null, error: null};
    }
    const result = await hub.sendJson(ROUTE, {proof: signed.proof, ...order});
    if (result.ok) {
      return {ok: true, task: result.data && typeof result.data.task === "string" ? result.data.task : null, error: null};
    }
    return {ok: false, task: null, error: result.data && typeof result.data.error === "string" ? result.data.error : `${result.status} ${result.text}`.trim()};
  }

  return {ROUTE, SIGN_ROUTE, LABEL, MAX, blocked, request, submit};
})();
if (typeof module === "object" && module.exports) {
  module.exports = HarbourGalaxyOrder;
}
