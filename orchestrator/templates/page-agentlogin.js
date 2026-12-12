  const AGENT_ROLES = [["mcp-read", "bi-eye", "Read"], ["mcp-write", "bi-pencil", "Write"], ["mcp-admin", "bi-shield-lock", "Admin"]];
  const AGENT_TONES = {pending: "neutral", approved: "neutral", enrolled: "ok", revoked: "bad", failed: "bad"};
  const agentLogin = {owner: null, box: null, list: null, picks: new Map()};

  /**
   * @param {Object} entry a pending enrolment of /api/agent-login/list.
   * @param {Array<string>} roles the ticked roles, sorted.
   * @returns {Object} the item the passkey signs: enrolment.enrol_item() built from what the row shows.
   */
  const agentItem = (entry, roles) => ({kind: "agent-enrol", id: entry.id, name: entry.name, user_code: entry.user_code, roles, issuer: entry.issuer, client_id: entry.client_id});

  async function refreshAgentLogins() {
    const owner = agentLogin.owner;
    const result = await sendJson("/api/agent-login/list", {});
    if (agentLogin.owner !== owner || !agentLogin.list) {
      return;
    }
    const view = result.ok && result.data ? result.data : null;
    const rows = view ? [...view.pending.map(pendingAgentRow), ...view.agents.map(enrolledAgentRow)] : [h("li", {class: "muted", role: "alert"}, `Agents could not be read: ${fail(result).join(" ")}`)];
    await fadeSwap(agentLogin.list, rows.length ? rows : [h("li", {class: "muted agent-none"}, "No agent waits or is enrolled.")]);
  }

  /**
   * @param {Object} entry the pending enrolment the row showed.
   * @param {Array<string>} roles the roles ticked in that row.
   * Signs the row's item with the passkey, approves it, then opens the issuer's verification page the row showed, where
   * the device grant completes.
   */
  async function approveAgent(entry, roles) {
    const fields = {id: entry.id, roles};
    const label = `Enrol agent ${revealed(entry.name)} with code ${revealed(entry.user_code)} as ${roles.join(", ")} at ${revealed(entry.issuer)}`;
    const signed = await signedProof("/api/agent-login/sign", fields, label, undefined, [agentItem(entry, roles)]);
    if (!signed) {
      return;
    }
    const result = await sendJson("/api/agent-login/approve", {...fields, proof: signed.proof});
    if (!result.ok || !result.data) {
      toast(`Agent ${revealed(entry.name)} not approved`, fail(result), false);
      return;
    }
    window.open(entry.verification, "_blank", "noopener");
    toast(`Agent ${revealed(entry.name)} approved`, ["Finish at the issuer in the new tab; the agent reports in by itself."], true);
    await refreshAgentLogins();
  }

  /**
   * @param {string} verb deny or revoke.
   * @param {Object} entry the row's enrolment or agent.
   */
  async function settleAgent(verb, entry) {
    const result = await sendJson(`/api/agent-login/${verb}`, {id: entry.id});
    const ended = result.ok && result.data && result.data.issuer_ended !== false;
    const lines = !result.ok ? fail(result) : ended ? [] : [`Revoked here; the issuer session was NOT ended: ${result.data.reason}`];
    toast(`${verb === "deny" ? "Denied" : "Revoked"}: ${revealed(entry.name)}`, lines, Boolean(ended));
    await refreshAgentLogins();
  }

  function pendingAgentRow(entry) {
    const picks = agentLogin.picks.get(entry.id) || new Set();
    agentLogin.picks.set(entry.id, picks);
    const approve = h("button", {type: "button", class: "btn small primary", "data-enrol": "approve", disabled: !picks.size || entry.state !== "pending", "aria-label": `Approve ${revealed(entry.name)}`,
      "data-tip": "Approve: your passkey signs the agent, its code and the ticked roles; the issuer's page opens to finish", on: {click: () => approveAgent(entry, [...picks].sort())}}, "🔑");
    const ticks = AGENT_ROLES.map(([role, glyph, words]) => {
      const box = h("input", {type: "checkbox", value: role, checked: picks.has(role), disabled: entry.state !== "pending", "aria-label": `${words}: ${role}`, on: {change: () => {
        if (box.checked) {
          picks.add(role);
        } else {
          picks.delete(role);
        }
        approve.disabled = !picks.size;
      }}});
      return h("label", {class: "agent-role", "data-role": role, "data-tip": `${words}: ${role}`}, box, icon(glyph));
    });
    return h("li", {class: "account-service agent-login", "data-enrol-id": entry.id, "data-state": entry.state},
      h("span", {class: "account-service-glyph"}, icon("bi-robot")),
      h("span", {class: "account-service-text"}, h("strong", {}, revealed(entry.name)),
        h("span", {class: "muted connection-state", "data-tip": `${revealed(entry.issuer)} · client ${revealed(entry.client_id)}`}, icon("bi-key"), " ", h("code", {class: "agent-code"}, revealed(entry.user_code)))),
      h("span", {class: "agent-roles", role: "group", "aria-label": "Roles"}, ticks), approve,
      iconBtn("bi-x-lg", `Deny ${revealed(entry.name)}`, "btn small ghost", () => settleAgent("deny", entry), "Deny: this agent gets no access"));
  }

  function enrolledAgentRow(agent) {
    const live = agent.issuer_ended !== true && (agent.state === "enrolled" || agent.issuer_ended === false);
    const roles = (agent.roles || []).map((role) => {
      const known = AGENT_ROLES.find(([name]) => name === role);
      return h("span", {class: "pill", "data-tone": "neutral", "data-role": role, "aria-label": role, "data-tip": role}, icon(known ? known[1] : "bi-question"));
    });
    const reason = agent.reason ? h("span", {class: "muted agent-reason", "data-tip": revealed(agent.reason)}, icon("bi-slash-circle")) : null;
    return h("li", {class: "account-service agent-login", "data-enrol-id": agent.id, "data-state": agent.state, "data-issuer-ended": String(agent.issuer_ended)},
      h("span", {class: "account-service-glyph"}, icon("bi-robot")),
      h("span", {class: "account-service-text"}, h("strong", {}, revealed(agent.name)), h("span", {class: "connection-state"}, pill(agent.state, AGENT_TONES[agent.state] || "neutral"), roles, reason)),
      live ? iconBtn("bi-sign-stop", `Revoke ${revealed(agent.name)}`, "btn small ghost", () => settleAgent("revoke", agent), "Revoke: ends the agent's session at the issuer and here") : null);
  }

  /**
   * @returns {HTMLElement} the account popup's Agents section, one per open popup: each enrolment waiting for the
   * operator with its user code, role ticks, Approve 🔑 and Deny, and each enrolled agent with its roles and Revoke;
   * every draw of the popup reads the list again.
   */
  function agentLoginSection() {
    if (agentLogin.owner !== accountDom) {
      agentLogin.owner = accountDom;
      agentLogin.picks = new Map();
      agentLogin.list = h("ul", {class: "account-services agent-logins", "aria-label": "Agents"});
      agentLogin.box = h("section", {class: "account-agents", "aria-label": "Agents"}, h("h3", {}, icon("bi-robot"), " Agents"), agentLogin.list);
    }
    refreshAgentLogins();
    return agentLogin.box;
  }
