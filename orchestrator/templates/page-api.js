  async function send(path, body, type) {
    try {
      const response = await fetch(path, {method: "POST", headers: {"X-Kvb-Orchestrator": "1", "Content-Type": type}, body, cache: "no-store"});
      const text = await response.text();
      let data = null;
      try {
        data = JSON.parse(text);
      } catch {
        data = null;
      }
      return {ok: response.ok, status: response.status, text, data};
    } catch (error) {
      return {ok: false, status: 0, text: String(error), data: null};
    }
  }
  const sendJson = (path, payload) => send(path, JSON.stringify(payload), "application/json");
  /**
   * @param {string} path a same-origin GET route answering JSON.
   * @returns {Promise<Object>} {ok, status, text, data} as send() gives them.
   */
  async function getJson(path) {
    try {
      const response = await fetch(path, {headers: {"X-Kvb-Orchestrator": "1"}, cache: "no-store"});
      const text = await response.text();
      let data = null;
      try {
        data = JSON.parse(text);
      } catch {
        data = null;
      }
      return {ok: response.ok, status: response.status, text, data};
    } catch (error) {
      return {ok: false, status: 0, text: String(error), data: null};
    }
  }
  const fail = (result) => [`${result.status} ${result.text}`.trim()];
  /**
   * @param {"accounts"|"openproject"|"matrix"|"hooks"|"mode-guarded"|"mode-free"} kind connect.py subcommand the row runs.
   * @param {string} url https base for openproject and matrix, "" for the others.
   */
  async function connectRow(kind, url = "") {
    const result = await sendJson("/api/operator/connect", {kind, url});
    toast(result.ok ? "Operator row added: run it in your terminal" : "No operator row", result.ok && result.data ? [result.data.task] : fail(result), result.ok);
  }
