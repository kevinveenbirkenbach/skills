(async () => {
  "use strict";
  const page = document.body.dataset;
  const say = (text) => {
    document.getElementById("callback-message").textContent = text;
  };
  const query = new URLSearchParams(window.location.search);
  const code = query.get("code") || "";
  const state = query.get("state") || "";
  window.history.replaceState(null, "", window.location.pathname);
  const host = Connections.sealingKey({host: {paired: true, seal: page.seal, fingerprint: page.fingerprint}}, globalThis.localStorage);
  if (host.error) {
    say(`OpenProject not connected: ${host.error}`);
    return;
  }
  try {
    const sealed = await Connections.seal(host.seal, code, page.purpose);
    const response = await fetch(page.route, {method: "POST", cache: "no-store", headers: {"Content-Type": "application/json", "X-Kvb-Orchestrator": "1"}, body: JSON.stringify({state, sealed})});
    const text = await response.text();
    let data = null;
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
    say(response.ok && data ? data.message : `OpenProject not connected: ${Connections.failure({status: response.status, text})}`);
  } catch (error) {
    say(`OpenProject not connected: the code could not be sealed for the host client (${error})`);
  }
})();
