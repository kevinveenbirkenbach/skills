const Islands = (() => {
  "use strict";
  const ROUTES = {state: "/api/state", view: "/api/view", "cloud-agents": "/api/cloud-agents"};
  const SSO_LOGIN = "/api/sso/login";
  const EMPTY = "null";

  async function fill(id, route) {
    const island = document.getElementById(id);
    if (island.textContent !== EMPTY) {
      return;
    }
    const response = await fetch(route, {cache: "no-store"});
    if (response.status === 401) {
      window.location.assign(SSO_LOGIN);
      await new Promise(() => undefined);
    }
    if (!response.ok) {
      throw new Error(`${route} answered ${response.status}`);
    }
    island.textContent = await response.text();
  }

  /**
   * @returns a promise that settles once the islands of ROUTES hold their documents. The hub leaves them null once SSO
   * binds browsers, as the session cookie alone loads the page; they are fetched here with the tab's session token
   * (228), and a tab without a live session is sent to the sign-in.
   */
  const ready = () => Promise.all(Object.entries(ROUTES).map(([id, route]) => fill(id, route)));

  return {ready};
})();
