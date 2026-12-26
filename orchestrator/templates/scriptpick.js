const ScriptPick = (() => {
  "use strict";
  const picks = new Map();

  const keyOf = (card) => `${card.id}@${card.sha256 || ""}`;
  const same = (one, other) => Object.keys(one).length === Object.keys(other).length && Object.keys(one).every((key) => one[key] === other[key]);
  const choicesOf = (card) => (Array.isArray(card.choices) ? card.choices : []);

  /**
   * @param {Object} card a command card of Match; its choices are {params, command} of an installed operator script
   * row (307, matching.py command_card()), [] for any other row.
   * @returns {Array<Array>} [param, values] of each param the choices vary, in the order they name them: the params whose
   * schema lists their values, each value once; [] for a card without choices.
   */
  function enums(card) {
    const choices = choicesOf(card);
    const keys = choices.length ? Object.keys(choices[0].params) : [];
    return keys.map((key) => [key, [...new Set(choices.map((choice) => choice.params[key]))]]).filter(([, values]) => values.length > 1);
  }

  /**
   * @param {Object} card a command card of Match.
   * @returns {Object} the params the card shows now: the operator's pick, else the row's own.
   */
  const picked = (card) => picks.get(keyOf(card)) || card.params || {};

  /**
   * @param {Object} card a command card of Match.
   * @returns {?Object} the choice of the picked params, null while they are the row's own or no choice holds them.
   */
  function choice(card) {
    const params = picked(card);
    return same(params, card.params || {}) ? null : choicesOf(card).find((entry) => same(entry.params, params)) || null;
  }

  /**
   * @param {Object} card a command card of Match.
   * @returns {string} the command its Accept signs and runs: the picked choice's, else the row's own.
   */
  const command = (card) => (choice(card) ? choice(card).command : card.command);

  /**
   * @param {Object} card a command card of Match.
   * @param {string} key one of its enums() params.
   * @param {string} value one of that param's values.
   * Keeps the pick for this exact row (its id and command digest); picking the row's own params again forgets it.
   */
  function pick(card, key, value) {
    const params = {...picked(card), [key]: value};
    if (same(params, card.params || {})) {
      picks.delete(keyOf(card));
    } else {
      picks.set(keyOf(card), params);
    }
  }

  /**
   * @param {Object} card a command card of Match.
   * @returns {Object} what its approval entry carries besides its own fields: {params} of the picked choice, which the hub
   * checks against the installed schema before it signs, else nothing.
   */
  const entryOf = (card) => (choice(card) ? {params: {...choice(card).params}} : {});

  /**
   * @param {Object} shown the inbox item of an approved operator entry.
   * @param {?Object} card the card the operator judged.
   * @param {Object} entry the approval entry.
   * @returns {?Object} shown with the command the approval signs: shown itself for any entry but an operator entry with
   * picked params, the command of the card's choice for those; null when no choice of the card holds them, so nothing is
   * signed.
   */
  function signedShown(shown, card, entry) {
    if (entry.kind !== "operator" || !entry.params) {
      return shown;
    }
    const found = card ? choicesOf(card).find((one) => same(one.params, entry.params)) : undefined;
    return found ? {...shown, command: found.command} : null;
  }

  return {enums, picked, choice, command, pick, entryOf, signedShown};
})();
if (typeof module === "object" && module.exports) {
  module.exports = ScriptPick;
}
