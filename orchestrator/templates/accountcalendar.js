const AccountCalendar = (() => {
  "use strict";
  const R = typeof Resources === "undefined" ? require("./resources.js") : Resources;
  const U = typeof UsageBar === "undefined" ? require("./usagebar.js") : UsageBar;
  const A = typeof AccountState === "undefined" ? require("./accountstate.js") : AccountState;
  const SPANS = {month: 1, quarter: 3, year: 12};
  const SPAN_LABELS = [["month", "Month"], ["quarter", "Next quarter"], ["year", "Year"]];
  const BACK_DAYS = 7;
  const SYMBOLS = {reset: "⟳", resubscribe: "📅", renew: "↻", end: "⛔"};
  const tokensIn = (entry, from, to) => entry.hours.filter(([t]) => t * 1000 >= from && t * 1000 < to).reduce((sum, [, tokens]) => sum + tokens, 0);

  /**
   * @param span - "month", "quarter" or "year".
   * @param now - epoch milliseconds.
   * @returns {from, to}: from the local midnight BACK_DAYS days before today, so the last week shows, to the same
   * wall clock SPANS[span] calendar months later.
   */
  function frame(span, now) {
    const start = new Date(now);
    start.setHours(0, 0, 0, 0);
    start.setDate(start.getDate() - BACK_DAYS);
    const end = new Date(start.getTime());
    end.setMonth(end.getMonth() + SPANS[span]);
    return {from: start.getTime(), to: end.getTime()};
  }

  /**
   * @param account - a stored account.
   * @returns the epoch milliseconds the subscription ends: the end of its resubscribe date with autorenew off, else
   * null for no end.
   */
  const endOf = (account) => (account.autorenew ? null : A.dayEnd(account.resubscribe));

  /**
   * @param span - frame() of the calendar.
   * @param at - epoch milliseconds.
   * @returns the percent of the span's width at which at sits.
   */
  const place = (span, at) => (100 * (at - span.from)) / (span.to - span.from);

  /**
   * @param row - {account, entry, limit, share, rate}: entry its usage {total, hours}, limit its weekly limit or the
   * estimate of it (null without either), share its used percent since the last reset, null while nobody knows it,
   * rate the percent per second its read values rise by, null without a forecast.
   * @param span - frame() of the calendar.
   * @param now - epoch milliseconds.
   * @param forecast - whether Auto forecast is on.
   * @returns one segment per weekly cycle inside the span and before the end: {start, stop} the cycle, {from, to}
   * its visible part, kind "past", "current" or "future", share the used percent (past: the tokens of the cycle
   * over the limit; current: row.share; future: a whole week at row.rate while forecast is on;
   * null where unknown), pace share minus the elapsed share of the cycle, color and paceName from it (null without
   * a share: neutral), and partial when the hours kept do not reach back to the cycle's start.
   */
  function segments(row, span, now, forecast) {
    const {account, entry, limit} = row;
    const end = endOf(account);
    const stop = end === null ? span.to : Math.min(span.to, end);
    const kept = now - 8 * 86400000;
    const found = [];
    let start = R.lastMoment(account.reset, span.from);
    while (start < stop) {
      const next = R.nextMoment(account.reset, start);
      const kind = next <= now ? "past" : start > now ? "future" : "current";
      let share = null;
      let week = 100;
      if (kind === "current") {
        share = row.share;
        week = U.weekShare(start, next, now);
      } else if (kind === "past" && limit !== null && limit > 0) {
        share = (100 * tokensIn(entry, start, next)) / limit;
      } else if (kind === "future" && forecast && row.rate !== null) {
        share = (row.rate * (next - start)) / 1000;
      }
      const pace = share === null ? null : U.pace(share, week);
      found.push({
        start, stop: next, from: Math.max(start, span.from), to: Math.min(next, stop), kind, share, week, pace,
        color: pace === null ? null : U.paceColor(pace), paceName: pace === null ? null : U.paceName(pace), partial: kind === "past" && start < kept,
      });
      start = next;
    }
    return found;
  }

  /**
   * @param account - a stored account.
   * @param span - frame() of the calendar.
   * @returns the marks inside the span in time order: {kind, at}, kind "reset" (⟳) at every weekly reset before
   * the end, "resubscribe" (📅) at the start of the resubscribe date, then "renew" (↻) at its end with autorenew on
   * or "end" (⛔) there with it off.
   */
  function marks(account, span) {
    const end = endOf(account);
    const found = [];
    let at = R.nextMoment(account.reset, span.from - 1);
    while (at < span.to && (end === null || at < end)) {
      if (at >= span.from) {
        found.push({kind: "reset", at});
      }
      at = R.nextMoment(account.reset, at);
    }
    const day = A.dayStart(account.resubscribe);
    if (day !== null) {
      found.push({kind: "resubscribe", at: day}, {kind: account.autorenew ? "renew" : "end", at: A.dayEnd(account.resubscribe)});
    }
    return found.filter((mark) => mark.at >= span.from && mark.at <= span.to).sort((a, b) => a.at - b.at);
  }

  /**
   * @param segment - one of segments().
   * @param date - formats epoch milliseconds as a date.
   * @returns the segment's tooltip: its dates, the used share and the pace.
   */
  function segmentText(segment, date) {
    const dates = `${date(segment.start)} – ${date(segment.stop)}`;
    if (segment.share === null) {
      return `${dates}: ${segment.kind === "future" ? "ahead, no forecast" : "used share unknown"}; pace unknown`;
    }
    const used = Math.round(segment.share);
    const d = Math.round(segment.pace);
    if (segment.kind === "current") {
      return `${dates}: this week; pace: ${U.paceText(segment.share, segment.week)}`;
    }
    const side = `${Math.abs(d)} points ${d < 0 ? "under" : "over"} the full week`;
    if (segment.kind === "future") {
      return `${dates}: forecast ${used} % at the rate of the last 24 hours; pace ${side}`;
    }
    return `${dates}: used ${used} %${segment.partial ? " (counted from the 8 days of hours kept)" : ""}; pace ${side}`;
  }

  /**
   * @param kind - a marks() kind.
   * @param at - its epoch milliseconds.
   * @param date - formats epoch milliseconds as a date.
   * @returns the mark's tooltip.
   */
  function markText(kind, at, date) {
    const words = {reset: "Weekly reset", resubscribe: "Resubscribe date", renew: "Autorenew: the subscription continues", end: "Ends: autorenew is off"};
    return `${SYMBOLS[kind]} ${words[kind]}, ${date(at)}`;
  }

  /**
   * @param rows - table rows {account, state}, the unassigned one with account null.
   * @returns the rows the calendar draws: stored accounts that are not inactive, in the given order.
   */
  const visible = (rows) => rows.filter((row) => row.account !== null && row.state !== "inactive");

  return {SPANS, SPAN_LABELS, BACK_DAYS, SYMBOLS, frame, endOf, place, segments, marks, segmentText, markText, visible};
})();
if (typeof module === "object" && module.exports) {
  module.exports = AccountCalendar;
}
