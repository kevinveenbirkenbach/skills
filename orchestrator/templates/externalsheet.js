  const externalsDom = {view: null, error: ""};

  async function readExternals() {
    const result = await getJson("/api/externals");
    externalsDom.view = result.ok && result.data ? result.data : null;
    externalsDom.error = externalsDom.view ? "" : Connections.failure(result);
  }

  const externalOf = (id) => ((externalsDom.view && externalsDom.view.principals) || []).find((row) => row.id === id) || null;
  const externalMark = (name, label) => h("span", {class: "muted", ...named(label)}, icon(name));

  function accessForm(row, label, redraw) {
    const view = externalsDom.view;
    const radio = h("input", {class: "field", type: "text", name: "radio", value: row.radio, required: true, autocomplete: "off", spellcheck: "false", maxlength: "200", placeholder: "Radio name",
      ...named("Radio name", "The name the principal sends, reads and works under; no agent, other principal or the operator may hold it"), "data-no-history": "one name per principal, signed with its access"});
    const key = h("input", {class: "field", type: "text", name: "key", value: row.key, required: true, autocomplete: "off", spellcheck: "false", maxlength: "43", placeholder: "Ed25519 public key",
      ...named("Ed25519 public key", "The principal's Ed25519 public key: 43 base64url characters; every request it sends must carry its signature"), "data-no-history": "public key pasted once"});
    const tick = (group, channel) => h("input", {type: "checkbox", name: `${group}:${channel}`, checked: row[group].includes(channel), ...named(`${group} ${channel}`)});
    const channels = h("table", {class: "mini external-acl"},
      h("tr", {}, h("th", {}, externalMark("bi-broadcast", "Channel")), h("th", {}, externalMark("bi-eye", "Reads the channel")), h("th", {}, externalMark("bi-send", "Sends on the channel"))),
      view.channels.map((channel) => h("tr", {"data-channel": channel}, h("td", {}, channel), h("td", {}, tick("read", channel)), h("td", {}, tick("post", channel)))));
    const scopes = h("table", {class: "mini external-scopes"}, view.areas.map((area) => h("tr", {"data-area": area}, h("td", {}, area),
      h("td", {}, h("select", {class: "field", name: `scope:${area}`, ...named(`${area} scope`)}, view.levels.map((level) => h("option", {value: level, selected: row.scopes[area] === level}, level)))))));
    const assignable = h("input", {type: "checkbox", name: "assignable", checked: row.signed ? row.assignable : !row.external, ...named("Assignable", "The operator may assign tasks to this principal")});
    const form = h("form", {class: "external-access-form", novalidate: true}, radio, row.held ? h("span", {class: "external-held", ...named("Name held", row.held)}, icon("bi-exclamation-octagon")) : null, key,
      row.fingerprint ? h("code", {class: "external-fingerprint", ...named("Key fingerprint")}, row.fingerprint) : null,
      channels, scopes, h("label", {class: "row"}, assignable, externalMark("bi-person-check", "Assignable")),
      h("button", {type: "submit", class: "btn primary small icon-only", ...named("Sign access", "Your passkey signs the radio name, the key, the channels and the scopes in one signature; nothing unticked is allowed")}, icon("bi-fingerprint")));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const picked = (group) => view.channels.filter((channel) => form.querySelector(`input[name="${group}:${channel}"]`).checked);
      const fields = {principal: row.id, name: radio.value.trim(), key: key.value.trim(), read: picked("read"), post: picked("post"),
        scopes: Object.fromEntries(view.areas.map((area) => [area, form.querySelector(`select[name="scope:${area}"]`).value])), assignable: assignable.checked};
      if (await principalSigned("/api/externals/access/sign", "/api/externals/access", fields, fields, `Access of ${label}`, [{kind: row.kind, ...fields, after: row.after.access}])) {
        await redraw("");
      }
    });
    return form;
  }

  async function tokenSigned(row, label, digest) {
    const fields = {principal: row.id, token: digest};
    return principalSigned("/api/externals/token/sign", "/api/externals/token", fields, fields, digest ? `New token of ${label}` : `Revoke the token of ${label}`,
      [{kind: externalsDom.view.kinds.token, ...fields, after: row.after.token}]);
  }

  function tokenRow(row, label, redraw, issued) {
    const issue = iconBtn("bi-key", "Issue token", "btn small soft", async () => {
      const token = b64url(crypto.getRandomValues(new Uint8Array(32)));
      if (await tokenSigned(row, label, hexOf(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(token))))) {
        await redraw(token);
      }
    }, "Draw a new token: your passkey signs its sha256, the hub never holds it and this page shows it once");
    const revoke = row.issued ? iconBtn("bi-x-lg", "Revoke token", "btn small ghost", async () => {
      if (await tokenSigned(row, label, "")) {
        await redraw("");
      }
    }, "Revoke the token: your passkey signs it and the next call is refused") : null;
    const shown = issued ? h("input", {class: "field", type: "text", readonly: true, name: "issued-token", value: issued, ...named("Token, shown once"), "data-no-history": "read-only credential to copy"}) : null;
    return h("div", {class: "row external-token", "data-issued": String(row.issued)}, externalMark(row.issued ? "bi-check-circle" : "bi-dash-circle", row.issued ? "A token is issued" : "No token"),
      h("span", {class: "spacer"}), issue, revoke, shown);
  }

  function assignForm(row, label) {
    const task = h("input", {class: "field", type: "text", name: "task", required: true, autocomplete: "off", spellcheck: "false", placeholder: "work/task", ...named("Task id"), "data-history": "external-task"});
    const form = h("form", {class: "row external-assign-form"}, task,
      h("button", {type: "submit", class: "btn primary small icon-only", ...named("Assign", `Your passkey signs the assignment; ${label} becomes the task's worker`)}, icon("bi-person-check")));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const fields = {task: task.value.trim(), principal: row.id};
      if (fields.task && await principalSigned("/api/externals/assign/sign", "/api/externals/assign", fields, fields, `Assign ${fields.task} to ${label}`, [{kind: externalsDom.view.kinds.assign, ...fields}])) {
        task.value = "";
      }
    });
    return form;
  }

  /**
   * @param {Object} node a confirmed person's principal node.
   * @returns {Element} the folded sheet of the principal's key with its fingerprint, channel ACL, data scopes,
   * assignability and token (requirement 318); the token shows once, right after it is drawn.
   */
  function externalSheet(node) {
    const box = h("div", {class: "principal-creds external-access", "data-principal": node.person.id, "aria-live": "polite"}, h("p", {class: "muted"}, "Reading access …"));
    const redraw = async (issued) => {
      await readExternals();
      const row = externalOf(node.person.id);
      if (!row) {
        box.replaceChildren(h("p", {class: "muted"}, externalsDom.error || "No principal"), btn("Retry", "btn small soft", () => redraw("")));
        return;
      }
      box.replaceChildren(...[accessForm(row, node.label, redraw), row.signed ? tokenRow(row, node.label, redraw, issued) : null, row.offers.includes("assign") ? assignForm(row, node.label) : null].filter(Boolean));
    };
    const sheet = h("details", {class: "principal-sheet external-sheet"}, h("summary", {}, externalMark("bi-shield-lock", "Access, key and token"), " Access …"), box);
    sheet.addEventListener("toggle", () => {
      if (sheet.open) {
        redraw("");
      }
    });
    return sheet;
  }
