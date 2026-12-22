const LoadBar = (() => {
  "use strict";
  const HELD_PATHS = ["/mcp"];
  const HELD_PREFIXES = ["/api/asks/", "/api/decisions/"];
  const LINGER_MS = 4000;
  const LINGER_ROWS = 8;
  const MILLIS = 1000;
  const open = new Map();
  const listeners = [];
  let recent = [];
  let serial = 0;

  /**
   * @param {string} path a request's path without its query.
   * @returns {boolean} whether the route holds its request open on purpose (the MCP session and the wait of an ask or a
   * decision), so it never counts as an open request.
   */
  const held = (path) => HELD_PATHS.includes(path) || HELD_PREFIXES.some((prefix) => path.startsWith(prefix));

  /**
   * @param {number} ms a duration in milliseconds.
   * @returns {string} the duration in seconds with one decimal, "1.2 s".
   */
  const words = (ms) => `${(ms / MILLIS).toFixed(1)} s`;

  /**
   * @param {string} header a Server-Timing value, "total;dur=12.3, repos;dur=4".
   * @returns {Object} {total, phases}: the total in milliseconds, null without one, and every other entry as
   * {name, ms}, slowest first; an entry without a numeric dur is dropped.
   */
  const parseServer = (header) => {
    const entries = String(header || "").split(",").map((part) => part.trim().split(";")).map(([name, ...params]) => {
      const dur = params.map((param) => param.trim()).find((param) => param.startsWith("dur="));
      return {name: name.trim(), ms: dur === undefined ? Number.NaN : Number(dur.slice("dur=".length))};
    }).filter((entry) => entry.name !== "" && Number.isFinite(entry.ms));
    const total = entries.find((entry) => entry.name === "total");
    return {total: total ? total.ms : null, phases: entries.filter((entry) => entry !== total).sort((a, b) => b.ms - a.ms)};
  };

  /**
   * @param {Object} server a parseServer() result.
   * @returns {string} "server 1.2 s: planets 0.9 s, orbits 0.2 s", "" for no total.
   */
  const serverWords = (server) => {
    if (server.total === null) {
      return "";
    }
    const named = server.phases.map((entry) => `${entry.name} ${words(entry.ms)}`).join(", ");
    return `server ${words(server.total)}${named ? `: ${named}` : ""}`;
  };

  const notify = () => listeners.forEach((listen) => listen());

  /**
   * @param {string} path a request's path without its query.
   * @param {number} now the moment it starts, epoch milliseconds.
   * @returns {?number} the id to finish() it with, null for a held route, which is not tracked.
   */
  const begin = (path, now) => {
    if (held(path)) {
      return null;
    }
    serial += 1;
    open.set(serial, {path, start: now});
    notify();
    return serial;
  };

  /**
   * @param {?number} id a begin() id.
   * @param {string} header the Server-Timing value of its answer, "" for none or a failed request.
   * @param {number} now the moment it ended, epoch milliseconds. A request that answered with a header lingers in rows()
   * for LINGER_MS, so its server phases can be read.
   */
  const finish = (id, header, now) => {
    const found = open.get(id);
    if (found === undefined) {
      return;
    }
    open.delete(id);
    if (header) {
      recent = [{...found, end: now, server: serverWords(parseServer(header))}, ...recent].slice(0, LINGER_ROWS);
    }
    notify();
  };

  /**
   * @param {number} now epoch milliseconds.
   * @returns {Object[]} the open requests {path, seconds, open: true} slowest first, then the answered ones of the last
   * LINGER_MS {path, seconds, open: false, server}, newest first.
   */
  const rows = (now) => {
    recent = recent.filter((row) => now - row.end < LINGER_MS);
    const running = [...open.values()].map((row) => ({path: row.path, seconds: Math.max(0, now - row.start) / MILLIS, open: true, server: ""}));
    running.sort((a, b) => b.seconds - a.seconds);
    return [...running, ...recent.map((row) => ({path: row.path, seconds: (row.end - row.start) / MILLIS, open: false, server: row.server}))];
  };

  /**
   * @param {string} path the request's path without its query.
   * @param {Promise<Response>} call the native fetch of it.
   * @returns {Promise<Response>} call itself, counted as open until it settles and, for an answer, with its
   * Server-Timing header kept; a held route is returned untouched.
   */
  const track = (path, call) => {
    const id = begin(path, Date.now());
    if (id === null) {
      return call;
    }
    return call.then((response) => {
      finish(id, response.headers.get("Server-Timing"), Date.now());
      return response;
    }, (error) => {
      finish(id, "", Date.now());
      throw error;
    });
  };

  return {held, words, parseServer, serverWords, begin, finish, rows, track, count: () => open.size, subscribe: (listen) => listeners.push(listen), HELD_PATHS, HELD_PREFIXES};
})();
