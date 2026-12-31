const UsageBar = (() => {
  "use strict";
  const COLORS = {green: [0.72, 0.19, 145], yellow: [0.88, 0.18, 95], orange: [0.76, 0.17, 60], red: [0.63, 0.23, 27]};
  const STOPS = [[-10, "green"], [0, "yellow"], [10, "orange"], [25, "red"]];
  const clamp = (value) => Math.min(100, Math.max(0, value));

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

  return {COLORS, STOPS, pace, paceStop, paceName, paceColor, paceText, weekShare, css};
})();
if (typeof module === "object" && module.exports) {
  module.exports = UsageBar;
}
