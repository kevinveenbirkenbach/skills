const NeedsYou = (() => {
  "use strict";
  const STAMP = {name: "needs", symbol: "✋", label: "Needs you", tone: "warn"};
  const ASKS = {device: "a browser or device login", confirm: "a yes or no answer", enter: "Enter", secret: "a password", terminal: "a terminal"};
  const ANSWERS = {confirm: [["yes", "Yes"], ["no", "No"]], enter: [["enter", "Press Enter"]]};

  /**
   * @param {Object} state the hub state.
   * @returns {Map<string, Object>} its needs_you rows (277) by task: one per running job whose command waits for the
   * operator, {job, task, command, kind, prompt, code, url, enter, until}.
   */
  const byTask = (state) => new Map((state.needs_you || []).map((row) => [row.task, row]));

  /**
   * @param {Object} state the hub state.
   * @returns {number} how many jobs wait for the operator: the dock's count badge.
   */
  const count = (state) => (state.needs_you || []).length;

  /**
   * @param {string} url the URL a device prompt names.
   * @returns {string|null} the URL when it is an absolute http or https URL, else null: the Open link never carries
   * another scheme.
   */
  function safeUrl(url) {
    try {
      const parsed = new URL(url);
      return parsed.protocol === "https:" || parsed.protocol === "http:" ? parsed.href : null;
    } catch {
      return null;
    }
  }

  /**
   * @param {Object} row a byTask() row.
   * @param {number} now the time now in epoch seconds.
   * @returns {string} the stamp's tooltip and aria-label: what the command waits for, its prompt line and the minutes
   * until it goes to the CLI.
   */
  function words(row, now) {
    const left = Number.isFinite(row.until) ? `; to the CLI in ${Math.max(0, Math.round((row.until - now) / 60))} min without your input` : "";
    return `Needs you: the command waits for ${ASKS[row.kind] || "you"}${row.prompt ? ` (${row.prompt})` : ""}${left}`;
  }

  /**
   * @param {Object} row a byTask() row.
   * @returns {Object} what its sheet holds (277, decision 3): {title, prompt, code, url, enter, answers, cli}: a device
   * prompt's code and safe URL (safeUrl()), enter when its Open also sends Enter; [answer, label] pairs for a confirm
   * (Yes, No) or enter prompt; cli true for a secret or a missing terminal, which never go through the hub.
   */
  function sheet(row) {
    const device = row.kind === "device";
    return {
      title: `✋ Needs you: ${ASKS[row.kind] || "your input"}`,
      prompt: row.prompt || "",
      code: device && row.code ? row.code : null,
      url: device && row.url ? safeUrl(row.url) : null,
      enter: device && row.enter === true,
      answers: ANSWERS[row.kind] || [],
      cli: row.kind === "secret" || row.kind === "terminal",
    };
  }

  /**
   * @param {string[]} order the deck order: card ids and the release card.
   * @param {Set<string>} needs the ids of the cards whose job waits for the operator.
   * @param {Set<string>} skipped the ids the operator skipped while they waited.
   * @returns {string[]} order with every waiting card the operator did not skip in front (277, decision 5), each group
   * in its order so far.
   */
  function front(order, needs, skipped) {
    const ahead = order.filter((id) => needs.has(id) && !skipped.has(id));
    return [...ahead, ...order.filter((id) => !ahead.includes(id))];
  }

  /**
   * @param {string[]} order the deck order: card ids and the release card.
   * @param {string[]} asks the ids of the asks new to the deck, oldest first: their agents stand still.
   * @param {string} held the id of the front card while the operator's hand is on it, "" otherwise.
   * @returns {string[]} order with the asks in front, or right behind held, so no card changes under a click.
   */
  function arrived(order, asks, held) {
    const rest = order.filter((id) => !asks.includes(id));
    const at = held ? rest.indexOf(held) + 1 : 0;
    return [...rest.slice(0, at), ...asks, ...rest.slice(at)];
  }

  /**
   * @param {string[]} order the deck order: card ids and the release card.
   * @param {Object} second {held, asks}: the held card and the ids of the asks arrived() last put behind it.
   * @returns {string[]} those of them that still stand right behind it, so none the operator moved since.
   */
  function following(order, second) {
    const at = order.indexOf(second.held);
    return at < 0 ? [] : second.asks.filter((id) => order.includes(id)).filter((id, index) => order[at + 1 + index] === id);
  }

  return {STAMP, ASKS, byTask, count, safeUrl, words, sheet, front, arrived, following};
})();
if (typeof module === "object" && module.exports) {
  module.exports = NeedsYou;
}
