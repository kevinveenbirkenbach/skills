  const principalsDom = {view: null, error: "", asked: 0, read: 0};

  /**
   * @returns {Promise<void>} settled once /api/principals answered; an answer older than the one principalsDom holds
   * changes nothing.
   */
  async function readPrincipals() {
    principalsDom.asked += 1;
    const ticket = principalsDom.asked;
    const result = await getJson("/api/principals");
    if (ticket < principalsDom.read) {
      return;
    }
    principalsDom.read = ticket;
    principalsDom.view = result.ok && result.data ? result.data : null;
    principalsDom.error = principalsDom.view ? "" : Connections.failure(result);
  }

  /**
   * @param {string} signPath the route answering the passkey challenge.
   * @param {string} route the route that acts once the proof holds.
   * @param {Object} fields what the challenge covers.
   * @param {Object} sent what the route takes besides the proof.
   * @param {string} label the passkey prompt's subject.
   * @param {Array<Object>} [expected] the items the page computed from what it showed; the passkey signs nothing else.
   * @returns {Promise<boolean>} whether the hub acted.
   */
  async function principalSigned(signPath, route, fields, sent, label, expected) {
    const signed = await signedProof(signPath, fields, label, undefined, expected);
    if (!signed) {
      return false;
    }
    const result = await sendJson(route, {...sent, proof: signed.proof});
    if (!result.ok || !result.data) {
      toast(`${label} failed`, fail(result), false);
      return false;
    }
    toast(`${label}: done`, [], true);
    return true;
  }

  const serviceSelect = (name) => h("select", {class: "field", name, "aria-label": "Service"}, PrincipalCreds.SERVICES.map(([id, label]) => h("option", {value: id}, label)));

  function credentialForm(node, redraw) {
    const service = serviceSelect("service");
    const url = h("input", {class: "field", type: "url", name: "url", placeholder: "https://service.example", autocomplete: "off", spellcheck: "false", "aria-label": "Service base url", "data-history": "principal-url"});
    const token = h("input", {class: "field", type: "password", name: "token", required: true, autocomplete: "off", spellcheck: "false", "aria-label": "Token of this principal", "data-no-history": "password"});
    const send = h("button", {type: "submit", class: "btn primary small", title: "Your passkey signs the digest of the token sealed to the host client, which stores it in the Secret Service"}, "Store with passkey");
    const form = h("form", {class: "principal-credential-form", novalidate: true}, service, url, token, send);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const secret = token.value.trim();
      token.value = "";
      if (!secret) {
        toast("Credential not sent", ["token must be pasted"], false);
        return;
      }
      const host = Connections.sealingKey(principalsDom.view, globalThis.localStorage);
      if (host.error) {
        toast("Credential not sent", [host.error], false);
        return;
      }
      const base = PrincipalCreds.urlOf(service.value, url.value);
      const label = `${PrincipalCreds.LABELS[service.value]} credential of ${node.label}`;
      send.disabled = true;
      const nonce = Connections.drawNonce();
      const sealed = await Connections.seal(host.seal, secret, Connections.secretPurpose(nonce));
      const fields = {principal: node.person.id, service: service.value, url: base, nonce, digest: await Connections.sealedDigest(sealed)};
      const kept = ((PrincipalCreds.of(principalsDom.view, fields.principal) || {}).credentials || []).find((entry) => entry.service === fields.service);
      const replaced = kept && kept.state !== "revoked" && kept.url !== fields.url ? [{kind: "credential-revoke", principal: fields.principal, service: fields.service, url: kept.url}] : [];
      const expected = [{kind: "credential", principal: fields.principal, service: fields.service, url: fields.url, credential: fields.digest, nonce}, ...replaced];
      const done = await principalSigned("/api/principals/credential/sign", "/api/principals/credential", fields, {...fields, sealed}, label, expected);
      send.disabled = false;
      if (done) {
        await redraw();
      }
    });
    return form;
  }

  function grantForm(node, redraw) {
    const service = serviceSelect("service");
    const target = h("input", {class: "field", type: "text", name: "target", required: true, autocomplete: "off", spellcheck: "false", placeholder: PrincipalCreds.TARGETS.matrix, "aria-label": "Room, project or repository", "data-history": "principal-target"});
    service.addEventListener("change", () => {
      target.placeholder = PrincipalCreds.TARGETS[service.value];
    });
    const form = h("form", {class: "principal-grant-form"}, service, target,
      h("button", {type: "submit", class: "btn primary small", title: "Your passkey signs the grant; nothing is allowed by default"}, "Grant with passkey"));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const fields = {action: "grant", principal: node.person.id, service: service.value, target: target.value.trim(), expires: PrincipalCreds.grantExpires(Date.now())};
      if (fields.target && await principalSigned("/api/principals/grant/sign", "/api/principals/grant", fields, fields, `Grant ${node.label} ${PrincipalCreds.LABELS[fields.service]} ${fields.target}`, [{kind: "grant", ...fields}])) {
        target.value = "";
        await redraw();
      }
    });
    return form;
  }

  function principalLists(node, redraw) {
    const row = PrincipalCreds.of(principalsDom.view, node.person.id);
    const revoke = (entry) => iconBtn("bi-x-lg", "Revoke", "btn small ghost", async () => {
      if (await principalSigned("/api/principals/credential/revoke/sign", "/api/principals/credential/revoke", {principal: node.person.id, service: entry.service},
        {principal: node.person.id, service: entry.service}, `Revoke the ${entry.label} credential of ${node.label}`, [{kind: "credential-revoke", principal: node.person.id, service: entry.service, url: entry.url}])) {
        await redraw();
      }
    }, `Revoke the ${entry.label} credential: your passkey signs it, the next call is refused and the host client clears it`);
    const ungrant = (grant) => iconBtn("bi-x-lg", "Revoke grant", "btn small ghost", async () => {
      const fields = {action: "revoke", principal: node.person.id, service: grant.service, target: grant.target};
      if (await principalSigned("/api/principals/grant/sign", "/api/principals/grant", fields, fields, `Revoke ${grant.label}`, [{kind: "grant", ...fields, expires: grant.expires}])) {
        await redraw();
      }
    }, `Revoke ${grant.label}: your passkey signs it and the next call is refused`);
    const renew = (grant) => iconBtn("bi-arrow-clockwise", "Renew grant", "btn small ghost", async () => {
      const fields = {action: "grant", principal: node.person.id, service: grant.service, target: grant.target, expires: PrincipalCreds.grantExpires(Date.now())};
      if (await principalSigned("/api/principals/grant/sign", "/api/principals/grant", fields, fields, `Renew ${grant.label} for ${PrincipalCreds.GRANT_DAYS} days`, [{kind: "grant", ...fields}])) {
        await redraw();
      }
    }, `Renew ${grant.label}: your passkey signs it for another ${PrincipalCreds.GRANT_DAYS} days`);
    const unbind = (session) => iconBtn("bi-link-45deg", "Unbind", "btn small ghost", async () => {
      const result = await sendJson("/api/principals/unbind", {session: session.session});
      toast(result.ok ? `${session.agent} unbound` : "Unbind failed", result.ok ? [] : fail(result), result.ok);
      await redraw();
    }, `Unbind ${session.agent}: the session acts as nobody from now on; no passkey needed, it only takes rights away`);
    const {binds, sessions} = PrincipalCreds.sessionsOf(principalsDom.view, node.person.id);
    const bindRows = binds.map((bind) => h("li", {class: "row", "data-bind": bind.id}, h("span", {}, `${bind.agent} asks to act as ${node.label} · session `, h("code", {}, bind.session)),
      h("span", {class: "spacer"}), btn("Bind with passkey", "btn small primary", async () => {
        if (await principalSigned("/api/principals/bind/sign", "/api/principals/bind", {id: bind.id}, {id: bind.id}, `Bind ${bind.agent} as ${node.label}`)) {
          await redraw();
        }
      })));
    return [
      h("h3", {}, "Credentials"),
      h("ul", {class: "mini principal-credentials"}, PrincipalCreds.credentialRows(row).map((entry) => h("li", {class: "row", "data-service": entry.service, "data-state": entry.state},
        h("span", {}, h("strong", {}, entry.label), " ", h("span", {class: "muted", title: entry.url}, entry.text)), h("span", {class: "spacer"}), entry.revocable ? revoke(entry) : null))),
      h("h3", {}, "Grants"),
      h("ul", {class: "mini principal-grants"}, PrincipalCreds.grantRows(row).length ? PrincipalCreds.grantRows(row).map((grant) => h("li", {class: "row", "data-grant": `${grant.service}:${grant.target}`},
        h("span", {}, grant.label, " ", h("span", {class: "muted"}, grant.until)), h("span", {class: "spacer"}), renew(grant), ungrant(grant))) : h("li", {class: "muted"}, "No grant: nothing is allowed by default.")),
      h("h3", {}, "Sessions"),
      h("ul", {class: "mini principal-sessions"}, [...bindRows, ...sessions.map((session) => h("li", {class: "row", "data-session": session.session},
        h("span", {}, `${session.agent} acts as ${node.label} · session `, h("code", {}, session.session)), h("span", {class: "spacer"}), unbind(session)))]),
    ];
  }

  /**
   * @returns {Element} the folded sheet of the agent sessions (325): every binding that waits, with the agent name, the
   * session key's fingerprint and for a rebind the fingerprint of the bound key it replaces (409); one passkey assertion
   * binds the plain ones together, while each rebind and each contested ask has its own, since neither rides along a batch; and every bound
   * session with Unbind; the hub never shows a key.
   */
  function callerSheet() {
    const box = h("div", {class: "caller-bindings", "aria-live": "polite"}, h("p", {class: "muted"}, "Reading agent sessions …"));
    const redraw = async () => {
      await readPrincipals();
      const view = principalsDom.view ? principalsDom.view.callers : null;
      if (!view) {
        box.replaceChildren(h("p", {class: "muted"}, principalsDom.error), btn("Retry", "btn small soft", redraw));
        return;
      }
      const plain = view.pending.filter((raw) => !signsAlone(raw)).map(bindRow);
      const signed = async (signs) => {
        if (await signBindings(signs)) {
          await redraw();
        }
      };
      const bindAll = plain.length ? btn(`Bind ${plain.length} with passkey`, "btn small primary", () => signed(plain)) : null;
      const alone = (raw) => btn(raw.replaces ? "Rebind with passkey" : "Bind this one with passkey", "btn small primary", () => signed([bindRow(raw)]));
      const unbind = (row) => iconBtn("bi-link-45deg", "Unbind", "btn small ghost", async () => {
        const result = await sendJson("/api/callers/unbind", {fingerprint: row.fingerprint});
        toast(result.ok ? `${row.agent} unbound` : "Unbind failed", result.ok ? [] : fail(result), result.ok);
        await redraw();
      }, `Unbind ${row.agent}: its key is never taken again; no passkey needed, it only takes rights away`);
      box.replaceChildren(...[
        h("h3", {}, "Waiting for your passkey"),
        h("ul", {class: "mini caller-pending"}, view.pending.length ? view.pending.map((raw) => h("li", {class: "row", "data-caller": raw.fingerprint},
          h("span", {}, `${raw.agent} · key `, h("code", {}, raw.fingerprint), raw.replaces ? [" ", replacedKey(raw.replaces)] : null, raw.contested ? ` · ${askedAgo(raw.contested)}` : null),
          signsAlone(raw) ? [h("span", {class: "spacer"}), alone(raw)] : null)) : h("li", {class: "muted"}, "No session waits for a binding.")),
        bindAll,
        h("h3", {}, "Bound"),
        h("ul", {class: "mini caller-bound"}, view.bound.length ? view.bound.map((row) => h("li", {class: "row", "data-caller": row.fingerprint},
          h("span", {}, `${row.agent} · key `, h("code", {}, row.fingerprint)), h("span", {class: "spacer"}), unbind(row))) : h("li", {class: "muted"}, "No session is bound."))].filter(Boolean));
    };
    const sheet = h("details", {class: "principal-sheet caller-sheet"}, h("summary", {}, "Agent sessions …"), box);
    sheet.addEventListener("toggle", () => {
      if (sheet.open) {
        redraw();
      }
    });
    return sheet;
  }

  /**
   * @param {Object} node a confirmed person's principal node.
   * @returns {Element} the person's belt field (311): its belt now, marked when overridden (signed here or set in
   * belts.yml), and a pick the operator's passkey signs, "" handing the belt back to the score; the hub keeps nothing
   * unsigned. A person without a GitHub login has no belt key and no field.
   */
  function beltField(node) {
    const slot = node.person.belt;
    if (!slot.key) {
      return h("p", {class: "muted principal-belt", "data-belt-key": ""}, icon("bi-dash-circle"), " No GitHub login: no belt");
    }
    const held = state.belts[slot.key] || null;
    const now = held ? `${held.belt}${held.override ? " (override)" : ""}` : "not known yet";
    const mark = held && held.override ? h("span", {class: "principal-belt-mark", "data-override": slot.signed ? "signed" : "file", ...named("Override", slot.signed ? `Belt: ${now}, signed in this sheet` : `Belt: ${now}, set in belts.yml`)}, icon("bi-pencil-square")) : null;
    const pick = h("select", {class: "field", name: "belt", ...named("Belt", `Belt: ${now}; pick one to override the score, Score to hand it back`)},
      h("option", {value: "", selected: !slot.signed}, "Score"), state.humans.belt.names.map((belt) => h("option", {value: belt, selected: slot.signed === belt}, belt)));
    const send = h("button", {type: "submit", class: "btn primary small icon-only", ...named("Sign belt", "Your passkey signs the belt; the hub keeps it only with that signature")}, icon("bi-fingerprint"));
    const form = h("form", {class: "principal-belt", "data-belt-key": slot.key, "data-belt": held ? held.belt : "", novalidate: true}, mark, pick, send);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const fields = {principal: node.person.id, belt: pick.value};
      const label = fields.belt ? `Belt ${fields.belt} for ${node.label}` : `Belt of ${node.label} back to the score`;
      send.disabled = true;
      const done = await principalSigned("/api/humans/belt/sign", "/api/humans/belt", fields, fields, label, [{kind: state.humans.belt.kind, ...fields, key: slot.key, after: slot.after}]);
      send.disabled = false;
      if (done) {
        await load();
        const fresh = humanNode(node.id);
        form.replaceWith(beltField(fresh || node));
      }
    });
    return form;
  }

  /**
   * @param {Object} node a confirmed person's principal node.
   * @returns {Element} the folded sheet of the principal's belt field, credentials, grants and sessions; no credential
   * ever reaches it.
   */
  function principalSheet(node) {
    const box = h("div", {class: "principal-creds", "data-principal": node.person.id, "aria-live": "polite"}, h("p", {class: "muted"}, "Reading credentials and grants …"));
    const redraw = async () => {
      await readPrincipals();
      if (!principalsDom.view) {
        box.replaceChildren(h("p", {class: "muted"}, principalsDom.error), btn("Retry", "btn small soft", redraw));
        return;
      }
      const row = PrincipalCreds.of(principalsDom.view, node.person.id);
      box.replaceChildren(...(PrincipalCreds.acting(row)
        ? [...principalLists(node, redraw), h("h3", {}, "Store a credential"), credentialForm(node, redraw), h("h3", {}, "Grant"), grantForm(node, redraw)]
        : [h("p", {class: "muted"}, "Only an internal principal with the operator or agent role holds credentials, grants and sessions."), ...principalLists(node, redraw)]));
    };
    const sheet = h("details", {class: "principal-sheet principal-creds-sheet"}, h("summary", {}, "Belt, credentials and grants …"), beltField(node), box);
    sheet.addEventListener("toggle", () => {
      if (sheet.open) {
        redraw();
      }
    });
    return sheet;
  }
