
const SlowRequests = (() => {
  "use strict";
  const ROUTE = "/api/slow";
  const SHOWN = 50;

  /**
   * @param {Object} row one entry of /api/slow: {ts, method, route, status, ms, phases}.
   * @returns {string[]} the line "time method route status seconds" as [when, method, route, status, took] and the phases,
   * slowest first, as the last element, "" without any.
   */
  const words = (row) => {
    const phases = Object.entries(row.phases || {}).sort((a, b) => b[1] - a[1]).map(([name, ms]) => `${name} ${LoadBar.words(ms)}`).join(", ");
    return [new Date(row.ts * 1000).toLocaleTimeString(), row.method, row.route, String(row.status), LoadBar.words(row.ms), phases];
  };

  /**
   * @returns {Element} the section "Slow requests" of the Machine leaf: the last SHOWN requests the hub answered in
   * `threshold` seconds or more, newest first, read from /api/slow, which the hub keeps on disk, so a frozen tab can be
   * looked at after a reload.
   */
  const section = () => {
    const list = h("div", {class: "slow-requests", role: "list"});
    const note = h("p", {class: "muted"}, "Loading");
    const load = async () => {
      try {
        const response = await fetch(ROUTE, {cache: "no-store"});
        const data = response.ok ? await response.json() : null;
        note.textContent = data ? `Requests over ${LoadBar.words(data.threshold * 1000)}: ${data.requests.length} kept` : "The hub did not answer";
        list.replaceChildren(...(data ? data.requests.slice(0, SHOWN) : []).map((row) => {
          const [when, method, route, status, took, phases] = words(row);
          return h("div", {class: "slow-row", role: "listitem"}, h("span", {}, when), h("code", {}, `${method} ${route}`), h("span", {}, status), h("strong", {}, took), phases ? h("small", {}, phases) : null);
        }));
      } catch {
        note.textContent = "The hub did not answer";
      }
    };
    load();
    const again = iconBtn("bi-arrow-clockwise", "Refresh", "btn small soft", load, "Refresh: read the slow requests again");
    return h("section", {class: "card", "aria-label": "Slow requests"}, h("h3", {}, "Slow requests"), note, list, again);
  };

  return {words, section, ROUTE};
})();
