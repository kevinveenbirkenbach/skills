const AccountState = (() => {
  "use strict";
  const EXHAUSTED = 99;
  const GREEN_ABOVE = 50;
  const AMBER_FROM = 10;
  const KEYS = ["provider", "email", "reset", "resubscribe", "autorenew", "limit", "note"];
  const RANK = {active: 0, exhausted: 1, inactive: 2};
  const SYMBOLS = {active: "✓", exhausted: "⏳", inactive: "✗"};
  const LABELS = {active: "Active", exhausted: "Exhausted", inactive: "Inactive"};
  const WHOLE = /^[0-9]+$/;

  /**
   * @param date - a resubscribe date YYYY-MM-DD, or "".
   * @returns the epoch milliseconds of the local midnight that ends the date, null for "".
   */
  function dayEnd(date) {
    if (!date) {
      return null;
    }
    const [year, month, day] = date.split("-").map(Number);
    return new Date(year, month - 1, day + 1).getTime();
  }

  /**
   * @param date - a resubscribe date YYYY-MM-DD, or "".
   * @returns the epoch milliseconds of the local midnight that starts the date, null for "".
   */
  function dayStart(date) {
    if (!date) {
      return null;
    }
    const [year, month, day] = date.split("-").map(Number);
    return new Date(year, month - 1, day).getTime();
  }

  /**
   * @param account - a stored account: {resubscribe, autorenew, ...}.
   * @param share - the percent of its limit used since the last reset, calibration and estimate included, null while
   * nobody knows it.
   * @param now - epoch milliseconds.
   * @returns "inactive" once the resubscribe date has passed with autorenew off, else "exhausted" at EXHAUSTED
   * percent used or more, else "active"; computed on every draw, never stored.
   */
  function state(account, share, now) {
    const end = dayEnd(account.resubscribe);
    if (end !== null && !account.autorenew && end <= now) {
      return "inactive";
    }
    return share >= EXHAUSTED ? "exhausted" : "active";
  }

  /**
   * @param account - a stored account.
   * @param found - state() of it.
   * @param share - the share state() judged.
   * @param next - the next reset as text.
   * @returns the tooltip that names why the account has its state.
   */
  function reason(account, found, share, next) {
    if (found === "inactive") {
      return `Inactive: the resubscribe date ${account.resubscribe} has passed and autorenew is off; a later date or autorenew on makes it active again`;
    }
    if (found === "exhausted") {
      return `Exhausted: ${Math.round(share)} % used, ${EXHAUSTED} % or more; active again at the next reset, ${next}`;
    }
    const until = account.resubscribe === "" ? "no resubscribe date" : account.autorenew ? `renews on ${account.resubscribe}` : `runs until ${account.resubscribe}`;
    const used = share === null ? `nobody knows its use; the next reset is ${next}` : `${Math.round(share)} % used, under ${EXHAUSTED} % until the next reset, ${next}`;
    return `Active: ${used}; ${until}`;
  }

  /**
   * @param rows - rows {account, state, next} of stored accounts.
   * @param current - the email of the account Claude Code logged in with, or null.
   * @returns a sorted copy: the current account first, then the active ones by next reset, soonest first, then
   * the exhausted ones by next reset, then the inactive ones; ties by email.
   */
  function order(rows, current) {
    const group = (row) => (row.account.email === current ? -1 : RANK[row.state]);
    return [...rows].sort((a, b) => group(a) - group(b) || a.next - b.next || a.account.email.localeCompare(b.account.email));
  }

  /**
   * @param sort - the column sort {key, dir} in force, or null for the default order.
   * @param key - the column head clicked.
   * @returns ascending on a first click, descending on a second, null (the default order) on a third.
   */
  function nextSort(sort, key) {
    if (!sort || sort.key !== key) {
      return {key, dir: "asc"};
    }
    return sort.dir === "asc" ? {key, dir: "desc"} : null;
  }

  /**
   * @param rows - rows in the default order.
   * @param value - the sort value of a row: a number, a string, a boolean, or null.
   * @param dir - "asc" or "desc".
   * @returns a sorted copy; rows without a value stay last either way and ties keep the default order.
   */
  function sortRows(rows, value, dir) {
    const sign = dir === "desc" ? -1 : 1;
    const compare = (a, b) => (typeof a === "string" || typeof b === "string" ? String(a).localeCompare(String(b)) : Number(a) - Number(b));
    const missing = (key) => key === null || key === undefined;
    return rows.map((row, index) => ({row, index, key: value(row)})).sort((a, b) => {
      if (missing(a.key) || missing(b.key)) {
        return Number(missing(a.key)) - Number(missing(b.key)) || a.index - b.index;
      }
      return sign * compare(a.key, b.key) || a.index - b.index;
    }).map((entry) => entry.row);
  }

  /**
   * @param account - a stored account, or the unsaved draft.
   * @param field - one of KEYS.
   * @param value - the new value of that field.
   * @returns the account as the save API takes it: every key of KEYS from account, only field changed.
   */
  const withField = (account, field, value) => Object.fromEntries(KEYS.map((key) => [key, key === field ? value : account[key]]));

  /**
   * @param field - one of KEYS.
   * @param raw - what the cell's input holds: text, {day, time} for reset, a boolean for autorenew.
   * @returns {value} as the save API takes it, or {error} for a limit that is no whole number.
   */
  function parseCell(field, raw) {
    if (field === "limit") {
      const text = String(raw).trim();
      if (text === "") {
        return {value: null};
      }
      return WHOLE.test(text) ? {value: Number(text)} : {error: "limit must be empty or a whole number of tokens"};
    }
    if (field === "reset") {
      return {value: {day: Number(raw.day), time: raw.time}};
    }
    if (field === "autorenew") {
      return {value: Boolean(raw)};
    }
    return {value: typeof raw === "string" && field !== "resubscribe" ? raw.trim() : raw};
  }

  const same = (before, after) => JSON.stringify(before) === JSON.stringify(after);

  /**
   * @param share - the percent of the limit used, as the Used/Remaining cell shows it, null while nobody knows it.
   * @param found - state() of the account.
   * @returns "green" above GREEN_ABOVE percent remaining, "amber" from AMBER_FROM to GREEN_ABOVE percent, null below
   * AMBER_FROM percent, without a share and for an exhausted or inactive account.
   */
  function tint(share, found) {
    const remaining = Math.max(0, 100 - share);
    if (share === null || found !== "active" || remaining < AMBER_FROM) {
      return null;
    }
    return remaining > GREEN_ABOVE ? "green" : "amber";
  }

  return {EXHAUSTED, KEYS, RANK, SYMBOLS, LABELS, GREEN_ABOVE, AMBER_FROM, dayEnd, dayStart, state, reason, order, nextSort, sortRows, withField, parseCell, same, tint};
})();
if (typeof module === "object" && module.exports) {
  module.exports = AccountState;
}
