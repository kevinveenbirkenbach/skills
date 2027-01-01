const ReleaseStates = (() => {
  "use strict";
  const ROWS = {
    key: {symbol: "🔑", label: "Waiting for your passkey", pill: "Passkey", tone: "warn", iconOnly: true},
    signed: {symbol: "✍️", label: "Signed", pill: "Signing", tone: "info"},
    runs: {symbol: "⏳", label: "Runs", pill: "Runs", tone: "run", moving: true},
    needs: {symbol: "✋", label: "Needs you", pill: "Needs you", tone: "warn"},
    done: {symbol: "✅", label: "Done", pill: "Done", tone: "ok"},
    failed: {symbol: "❌", label: "Failed", pill: "Failed", tone: "bad"},
  };
  const OPEN_JOBS = new Set(["queued", "running"]);

  /**
   * @param {string} phase key while the passkey has not answered, signed once it did.
   * @param {boolean} command whether the row runs as a job (a command card).
   * @param {Object|null|undefined} item the row's inbox item now, undefined once the hub dropped it.
   * @returns {Object} {name, symbol, label, pill, tone, iconOnly, moving} of the row's chip (204): a signed command
   * follows its job, Runs while it is queued or running, Needs you while its running job waits for the operator (277),
   * Done exit 0 or Exit N after, refused when its job never started; every other signed row is done at the signature.
   * iconOnly marks the key state (222): the chip shows only the turning key, its label stays the tooltip and aria-label.
   * pill is the word the state pill shows in the decision column (273), label its tooltip; moving marks the one state
   * whose pill shows the running hourglass, Runs.
   */
  function rowState(phase, command, item) {
    if (phase === "key") {
      return {name: "key", ...ROWS.key};
    }
    const job = item && item.job;
    if (!command || item === undefined) {
      return {name: "done", ...ROWS.done};
    }
    if (!job) {
      return {name: "signed", ...ROWS.signed};
    }
    if (job.status === "running" && job.needs_you) {
      return {name: "needs", ...ROWS.needs};
    }
    if (OPEN_JOBS.has(job.status)) {
      return {name: "runs", ...ROWS.runs};
    }
    if (job.status === "refused") {
      return {name: "refused", ...ROWS.failed, label: "Not started", pill: "Not started"};
    }
    return job.code === 0 ? {name: "done", ...ROWS.done, label: "Done, exit 0"} : {name: "failed", ...ROWS.failed, label: `Exit ${job.code}`, pill: `Exit ${job.code}`};
  }

  /**
   * @param {string[]} names the rowState() names of the released rows, empty before any release.
   * @param {number} waiting how many new decisions wait for a release.
   * @returns {Object} {name, symbol, label, tone, disabled, iconOnly} of the Release button: the key state of the rows
   * while any row waits for the passkey (222: only the turning key, its label the tooltip and aria-label), else Release
   * while nothing was released yet or new decisions wait, even beside rows that still run, else Released while any row
   * is signed or runs, All released once every row settled.
   */
  function buttonState(names, waiting = 0) {
    if (names.includes("key")) {
      return {name: "key", ...ROWS.key, disabled: true};
    }
    if (!names.length || waiting > 0) {
      return {name: "release", symbol: "🔑", label: "Release", tone: "accept", disabled: false};
    }
    if (names.some((name) => name === "signed" || name === "runs" || name === "needs")) {
      return {name: "released", symbol: "⏳", label: "Released", tone: "run", disabled: true};
    }
    return {name: "settled", symbol: "✅", label: "All released", tone: "ok", disabled: true};
  }

  const STAMPS = {signed: "Signing", runs: "Running", needs: "Needs you", done: "Done"};

  /**
   * @param {Object} found a rowState() of a released card.
   * @returns {Object|null} {name, symbol, label, tone} of the card's stamp in the deck and the peek row (230): ✍️ Signing,
   * ⏳ Running, ✅ Done, ❌ Exit N, the words for its tooltip; null while the card waits for the key, which the release card
   * shows.
   */
  function stamp(found) {
    if (found.name === "key") {
      return null;
    }
    return {name: found.name, symbol: found.symbol, tone: found.tone, label: STAMPS[found.name] || found.label};
  }

  /**
   * @param {Array<Object>} released the released rows in release order, each with its card and decision.
   * @param {Array<Array>} picked the [card, decision] pairs still decided, in stack order.
   * @returns {Array<Object>} one {card, decision, released} per card id (230): every released row in its order, then each
   * decided pair no released row holds with released null, so a release changes the row's state in place and never adds
   * a second row.
   */
  function rowsByCard(released, picked) {
    const ids = new Set(released.map((row) => row.card.id));
    return [
      ...released.map((row) => ({card: row.card, decision: row.decision, released: row})),
      ...picked.filter(([card]) => !ids.has(card.id)).map(([card, decision]) => ({card, decision, released: null})),
    ];
  }

  /**
   * @param {number} decided how many decisions wait for the release.
   * @param {string[]} names the rowState() names of the released rows.
   * @param {number} lingers until when (epoch ms) the release card stays after the last signature.
   * @param {number} now the time now (epoch ms).
   * @returns {boolean} whether the release card is in the deck (230): only while something needs the operator, a
   * decision to release, a row waiting for the key, a row whose job needs the operator (277) or a failed row until it
   * is dismissed (244), and for the short linger after the signature; signed, running and done rows never hold it.
   */
  function cardShows(decided, names, lingers, now) {
    return decided > 0 || names.includes("key") || names.includes("needs") || names.includes("failed") || now < lingers;
  }

  return {ROWS, rowState, buttonState, stamp, rowsByCard, cardShows};
})();
if (typeof module === "object" && module.exports) {
  module.exports = ReleaseStates;
}
