const UsageBar = (() => {
  "use strict";
  const COLORS = {green: [0.72, 0.19, 145], yellow: [0.88, 0.18, 95], orange: [0.76, 0.17, 60], red: [0.63, 0.23, 27]};
  const STOPS = [[-10, "green"], [0, "yellow"], [10, "orange"], [25, "red"]];
  const DAY = 86400000;
  const clamp = (value) => Math.min(100, Math.max(0, value));
  const tokensFrom = (entry, bound) => entry.hours.filter(([t]) => t * 1000 >= bound).reduce((sum, [, tokens]) => sum + tokens, 0);

  /**
   * @param share - percent of the limit used.
   * @param week - percent of the reset week elapsed.
   * @returns the pace d: share minus week, in percent points; above 0 the account is used ahead of the week.
   */
  const pace = (share, week) => share - week;

  /**
   * @param d - pace() in percent points.
   * @returns [l, c, h] in OKLCH, linear between the stops -10 green, 0 yellow, +10 orange and +25 red; a d beyond
   * them takes the nearest end.
   */
  function paceStop(d) {
    const at = Math.min(STOPS[STOPS.length - 1][0], Math.max(STOPS[0][0], d));
    const upper = STOPS.findIndex(([stop]) => stop >= at);
    const [to, high] = STOPS[upper];
    if (to === at) {
      return COLORS[high];
    }
    const [from, low] = STOPS[upper - 1];
    const part = (at - from) / (to - from);
    return COLORS[low].map((value, index) => value + (COLORS[high][index] - value) * part);
  }

  /**
   * @param d - pace() in percent points.
   * @returns the name of the stop nearest to d, for the bar's data-pace.
   */
  const paceName = (d) => STOPS.reduce((best, stop) => (Math.abs(stop[0] - d) < Math.abs(best[0] - d) ? stop : best))[1];

  const css = ([l, c, h]) => `oklch(${l.toFixed(3)} ${c.toFixed(3)} ${h.toFixed(1)})`;
  const paceColor = (d) => css(paceStop(d));

  /**
   * @param last - the last reset, epoch milliseconds.
   * @param next - the next reset, epoch milliseconds.
   * @param now - epoch milliseconds.
   * @returns the percent of the reset week elapsed at now, 0 to 100.
   */
  const weekShare = (last, next, now) => clamp(next > last ? (100 * (now - last)) / (next - last) : 0);

  /**
   * @param share - percent of the limit used.
   * @param week - weekShare() in percent.
   * @returns the bar's tooltip: used 42 %, week 35 %: 7 points ahead.
   */
  function paceText(share, week) {
    const d = Math.round(share) - Math.round(week);
    return `used ${Math.round(share)} %, week ${Math.round(week)} %: ${Math.abs(d)} points ${d < 0 ? "behind" : "ahead"}`;
  }

  /**
   * @param limit - the account's weekly token limit, a whole number from 0, its estimate from /api/accounts, or null
   * without either.
   * @param entry - the account's usage from /api/accounts: {total, hours: [[t, tokens]]}, t in epoch seconds.
   * @param calibration - {share, at} from /api/accounts, at in epoch seconds, or undefined.
   * @param last - the account's last reset, epoch milliseconds.
   * @returns {share, used, calibrated}: share the percent of the limit used since the last reset, the calibration's
   * share plus the tokens of the hours from its at when it is not older than the reset, else the tokens of the hours
   * from the reset; used the tokens that share stands for. An hour counts once its start is at or after the bound.
   * With limit null the share stays at the calibration's, 0 without one, and used is null.
   */
  function usage(limit, entry, calibration, last) {
    const calibrated = Boolean(calibration) && calibration.at * 1000 >= last;
    if (limit === null) {
      return {share: calibrated ? calibration.share : 0, used: null, calibrated};
    }
    const counted = tokensFrom(entry, calibrated ? calibration.at * 1000 : last);
    const percent = limit > 0 ? (100 * counted) / limit : counted > 0 ? 100 : 0;
    const share = (calibrated ? calibration.share : 0) + percent;
    return {share, used: Math.round((share * limit) / 100), calibrated};
  }

  /**
   * @param limit - the account's weekly token limit, above 0.
   * @param entry - the account's usage as usage() takes it.
   * @param share - usage().share now.
   * @param now - epoch milliseconds.
   * @param next - the account's next reset, epoch milliseconds.
   * @returns {share, full}: share the percent expected at next when the tokens of the hours of the last 24 h keep
   * their rate; full the epoch milliseconds the share reaches 100 % when that comes before next, else null.
   */
  function forecast(limit, entry, share, now, next) {
    const rate = (100 * tokensFrom(entry, now - DAY)) / limit / DAY;
    const full = share >= 100 ? now : rate > 0 ? now + (100 - share) / rate : Infinity;
    return {share: share + rate * (next - now), full: full < next ? full : null};
  }

  return {COLORS, STOPS, pace, paceStop, paceName, paceColor, paceText, weekShare, css, usage, forecast};
})();
if (typeof module === "object" && module.exports) {
  module.exports = UsageBar;
}
