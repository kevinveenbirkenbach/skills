const PrincipalCreds = (() => {
  "use strict";
  const SERVICES = [["matrix", "Matrix"], ["openproject", "OpenProject"], ["github", "GitHub"], ["gitea", "Gitea"]];
  const LABELS = Object.fromEntries(SERVICES);
  const STATES = {queued: "Waiting for the host client", stored: "Stored in the Secret Service", failed: "Not stored", revoking: "Revoking: waits until the host client cleared it", revoked: "Revoked"};
  const TARGETS = {matrix: "!room:server", openproject: "project id", github: "owner/repo", gitea: "owner/repo"};
  const FIXED_URL = {github: "https://github.com"};
  const ACTING_ROLES = ["operator", "agent"];
  const GRANT_DAYS = 30;

  /**
   * @param {Object|null} view the answer of GET /api/principals.
   * @param {string} id a principal's 16-hex id.
   * @returns {Object|null} that principal's row of the view.
   */
  function of(view, id) {
    return view && Array.isArray(view.principals) ? view.principals.find((row) => row.id === id) || null : null;
  }

  /**
   * @param {Object|null} row a principal row of the view.
   * @returns {boolean} whether the principal may hold credentials, grants and sessions: internal with the operator or agent role.
   */
  function acting(row) {
    return Boolean(row) && row.scope === "internal" && (row.roles || []).some((role) => ACTING_ROLES.includes(role));
  }

  /**
   * @param {Object|null} row a principal row of the view.
   * @returns {Object[]} one entry per service: {service, label, state, text, url, revocable}; no entry ever holds a credential.
   */
  function credentialRows(row) {
    const stored = row ? row.credentials || [] : [];
    return SERVICES.map(([service, label]) => {
      const found = stored.find((entry) => entry.service === service);
      if (!found) {
        return {service, label, state: "none", text: "No credential", url: "", revocable: false};
      }
      const text = `${STATES[found.state] || found.state}${found.reason && found.state !== "stored" ? ` · ${found.reason}` : ""}`;
      return {service, label, state: found.state, text, url: found.url, revocable: found.state !== "revoked"};
    });
  }

  /**
   * @param {Object|null} row a principal row of the view.
   * @returns {Object[]} {service, target, label, expires, until} of each grant, oldest first; until names the day it ends.
   */
  function grantRows(row) {
    return (row ? row.grants || [] : []).map((grant) => ({service: grant.service, target: grant.target, label: `${LABELS[grant.service] || grant.service} ${grant.target}`,
      expires: grant.expires, until: typeof grant.expires === "number" ? `until ${new Date(grant.expires * 1000).toISOString().slice(0, 10)}` : ""}));
  }

  /**
   * @param {number} now the current epoch in milliseconds.
   * @returns {number} the epoch second a grant signed now ends: GRANT_DAYS ahead; renewing signs a new one.
   */
  const grantExpires = (now) => Math.floor(now / 1000) + GRANT_DAYS * 86400;

  /**
   * @param {Object|null} view the answer of GET /api/principals.
   * @param {string} id a principal's 16-hex id.
   * @returns {Object} {binds, sessions}: the pending bind requests and the bound sessions of that principal.
   */
  function sessionsOf(view, id) {
    const binds = view && Array.isArray(view.binds) ? view.binds.filter((bind) => bind.principal === id) : [];
    const sessions = view && Array.isArray(view.sessions) ? view.sessions.filter((session) => session.principal === id) : [];
    return {binds, sessions};
  }

  /**
   * @param {string} service one of SERVICES.
   * @param {string} typed the url the operator typed.
   * @returns {string} the base the credential belongs to: GitHub's own, else the typed one without a trailing slash.
   */
  function urlOf(service, typed) {
    return FIXED_URL[service] || String(typed || "").trim().replace(/\/+$/u, "");
  }

  return {SERVICES, LABELS, STATES, TARGETS, FIXED_URL, GRANT_DAYS, of, acting, credentialRows, grantRows, grantExpires, sessionsOf, urlOf};
})();
if (typeof module === "object" && module.exports) {
  module.exports = PrincipalCreds;
}
