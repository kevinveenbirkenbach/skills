const AccountUse = (() => {
  "use strict";
  const KINDS = {read: "read", hand: "by hand", estimated: "estimated", reset: "reset, not read since", none: "not read yet"};
  const ERRORS = {
    "signed-out": "Claude Code is not signed in on this computer", missing: "Claude Code is not installed at its usual place", failed: "Claude Code ended with an error",
    silent: "Claude Code gave no answer in time", refused: "Claude Code got no figures itself; the hub waits an hour", form: "the answer has a form the hub does not know",
    turn: "the run took a turn, so its answer does not count; the hub waits an hour", changed: "the account changed during the run",
    unused: "its week begins with the first use, so there is no value yet",
  };
  const MINUTE = 60000;

  /**
   * @param epoch - a reset in epoch seconds.
   * @returns {day, time}: the weekly moment in local time, to the minute, as Resources.nextMoment() takes it.
   */
  function momentOf(epoch) {
    const at = new Date(Math.round((epoch * 1000) / MINUTE) * MINUTE);
    return {day: at.getDay(), time: `${String(at.getHours()).padStart(2, "0")}:${String(at.getMinutes()).padStart(2, "0")}`};
  }

  /**
   * @param use - the use of an account from /api/accounts: {kind, share, at, resets, forecast, models}.
   * @param last - its last reset, epoch milliseconds.
   * @returns use, or once its week ended while the page stood open the same use without a value of this week.
   */
  function current(use, last) {
    if (use.share === null || use.at * 1000 >= last) {
      return use;
    }
    return {...use, kind: use.resets === null ? "none" : "reset", share: null, forecast: null};
  }

  /**
   * @param use - current() of an account.
   * @param moment - formats epoch milliseconds as day and time.
   * @returns when the week is used up at the present rate, that it lasts, or that there is no forecast yet.
   */
  function forecastText(use, moment) {
    if (use.forecast === null) {
      return "no forecast yet";
    }
    if (use.forecast.full === null) {
      return "lasts until the reset";
    }
    return use.share !== null && use.share >= 100 ? "used up" : `full on ${moment(use.forecast.full * 1000)}`;
  }

  const soonest = (rows) => rows.reduce((first, row) => (first === null || row.next < first.next ? row : first), null);

  /**
   * @param rows - rows {state, next, use} of stored accounts, state AccountState.state(), next the coming reset.
   * @returns the row whose week begins anew first, null without an account that goes on.
   */
  const refill = (rows) => soonest(rows.filter((row) => row.state !== "inactive"));

  /**
   * @param rows - as refill() takes them.
   * @returns {row, why}: the account to take now and why. "ends": it has something left and its week ends first;
   * "reset": the same, nobody read it since its reset; "unread": no account with a known value has something left and
   * nobody ever read this one; "none": every account is used up and row is filled again first; "unknown", without a
   * row: every account was reset and none was read since. null without an account that goes on.
   */
  function take(rows) {
    const open = rows.filter((row) => row.state === "active");
    if (open.length && rows.every((row) => row.state === "inactive" || row.use.kind === "reset")) {
      return {row: null, why: "unknown"};
    }
    const known = soonest(open.filter((row) => row.use.kind !== "none"));
    if (known) {
      return {row: known, why: known.use.kind === "reset" ? "reset" : "ends"};
    }
    const unread = soonest(open);
    if (unread) {
      return {row: unread, why: "unread"};
    }
    const first = refill(rows);
    return first && {row: first, why: "none"};
  }

  /**
   * @param advice - take().
   * @param moment - formats epoch milliseconds as day and time.
   * @returns the reason in words, without the name of the account.
   */
  function takeText(advice, moment) {
    if (advice.why === "unknown") {
      return "Nobody knows: every account was reset and none was read since";
    }
    const at = moment(advice.row.next);
    if (advice.why === "none") {
      return `Every account is used up; the first one is filled again on ${at}`;
    }
    if (advice.why === "unread") {
      return "Nobody read its use yet, and every account with a known use is used up";
    }
    const left = advice.why === "reset" ? "it was reset and not read since" : `${Math.round(100 - advice.row.use.share)} % of it is left`;
    return `Its week ends first, on ${at}, and ${left}; what is left then is lost`;
  }

  /**
   * @param reader - how the last run on the host went, from /api/accounts: {account, checked, error, until}.
   * @returns why the host has no new value, "" when the last run read one.
   */
  function troubleText(reader) {
    if (reader.checked === null) {
      return "The host did not look yet; the timer kvb-orchestrator-use does it";
    }
    if (reader.error) {
      return `Not read: ${ERRORS[reader.error]}`;
    }
    return reader.account === "" ? "The account signed in on this computer is not in this list, so its value shows nowhere" : "";
  }

  return {KINDS, ERRORS, momentOf, current, forecastText, refill, take, takeText, troubleText};
})();
if (typeof module === "object" && module.exports) {
  module.exports = AccountUse;
}
