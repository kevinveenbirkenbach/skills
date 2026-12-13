  let accountDom = null;

  /**
   * @returns {Promise<{view: Object}|{error: string}>} /api/connections, or why it could not be read: an HTTP status
   * with the hub's text, or no answer within Connections.READ_MS.
   */
  async function readConnections() {
    try {
      const response = await fetch("/api/connections", {cache: "no-store", signal: AbortSignal.timeout(Connections.READ_MS)});
      const text = await response.text();
      let data = null;
      try {
        data = JSON.parse(text);
      } catch {
        data = null;
      }
      return response.ok && data && data.services ? {view: data} : {error: Connections.failure({status: response.status, text})};
    } catch (error) {
      const timedOut = error && error.name === "TimeoutError";
      return {error: Connections.failure({status: 0, text: timedOut ? `no answer within ${Connections.READ_MS / 1000} seconds` : String(error)})};
    }
  }

  /**
   * @param {string} path the sign route.
   * @param {string} route the route that takes the fields with the proof.
   * @param {Object} fields what the passkey signs (the sign route's body).
   * @param {Object} sent what the route takes besides the proof.
   * @param {string} label the passkey prompt's and the toast's subject.
   * @param {Array<Object>} expected the items the page computed from what it showed; the passkey signs nothing else.
   * @returns {Promise<{data: Object}|{error: string}>} the route's answer once the passkey signed and the hub accepted
   * it, else why not.
   */
  async function signedConnection(path, route, fields, sent, label, expected) {
    const signed = await signedProof(path, fields, label, undefined, expected);
    if (!signed) {
      return {error: "not signed: the passkey gave no signature"};
    }
    const result = await sendJson(route, {...sent, proof: signed.proof});
    if (!result.ok || !result.data) {
      toast(`${label} failed`, fail(result), false);
      return {error: Connections.failure(result)};
    }
    return {data: result.data};
  }

  function serviceRows() {
    const dom = accountDom;
    return h("ul", {class: "account-services", "aria-label": "Services"}, Connections.rows(dom.view, nowSeconds(), Boolean(dom.error)).map((row) => h("li", {
      class: "account-service", "data-service": row.id, "data-connected": row.connected === null ? "" : String(row.connected)},
    h("span", {class: "account-service-glyph"}, icon(row.glyph)),
    h("span", {class: "account-service-text"}, h("strong", {}, row.label), h("span", {class: "muted connection-state", title: row.detail || row.state}, row.state)),
    h("button", {type: "button", class: "btn small soft account-service-open", "data-open": row.id, title: `${row.action} ${row.label}: a few short steps`, on: {click: () => serviceSheet(row.id)}}, `${row.action} ›`))));
  }

  /**
   * @param {string} typed the code kvb-orchestrator-connections --code printed.
   * @param {number} slot the pairing slot the host row shows (host_view() after); the passkey signs only an offer
   * anchored to it, never one the hub moved ahead.
   * @returns {Promise<boolean>} whether the passkey paired the offered key; the passkey prompt names the code and the
   * key fingerprint this page computes from the offered keys, which the operator compares with the one the host
   * printed, and this browser then pins that key, replacing any older pin.
   */
  async function pairHost(typed, slot) {
    let shown = null;
    const label = async (data) => {
      const item = data && data.item;
      shown = item && typeof item.sign === "string" && typeof item.seal === "string" ? {seal: item.seal, fingerprint: await Connections.hostFingerprint(item.sign, item.seal)} : null;
      return shown ? `Pair the host with code ${typed}, key fingerprint ${shown.fingerprint}` : `Pair the host with code ${typed}`;
    };
    const offered = (data) => {
      const item = data && data.item;
      const shaped = item && shown && Object.keys(item).sort().join() === "after,fingerprint,kind,seal,sign" && item.kind === "host-pair" && item.seal === shown.seal && item.fingerprint === shown.fingerprint && item.after === slot;
      return shaped ? [{kind: "host-pair", sign: item.sign, seal: item.seal, fingerprint: shown.fingerprint, after: item.after}] : null;
    };
    const signed = await signedProof("/api/host/pair/sign", {code: typed}, label, undefined, answerBound(offered));
    if (!signed || !shown) {
      return false;
    }
    const result = await sendJson("/api/host/pair", {code: typed, proof: signed.proof});
    if (!result.ok || !result.data) {
      toast("Host client not paired", fail(result), false);
      return false;
    }
    Connections.pinHost(globalThis.localStorage, shown);
    return true;
  }

  /**
   * @returns {Element|null} the host client's pairing: paired with its fingerprint, or why no secret can be sent yet,
   * a warning when the hub's key is not the one this browser pinned, and one field for the code the host client
   * prints, which the passkey pairs; no offer is listed. Null while unread.
   */
  function hostRow() {
    const host = accountDom.view && accountDom.view.host;
    if (!host) {
      return null;
    }
    const code = h("input", {class: "field", type: "text", name: "code", required: true, autocomplete: "off", spellcheck: "false", placeholder: "ABCD-EFGH-IJKL",
      "aria-label": "Enter the code the host shows", "data-no-history": "a pairing code is typed once"});
    const button = h("button", {type: "submit", class: "btn small primary"}, "Pair");
    const form = h("form", {class: "account-pair", novalidate: true}, h("label", {class: "acct-label"}, "Enter the code the host shows", code), button, h("span", {class: "muted pair-slot"}, `Pairing slot #${host.after}`));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const typed = code.value.trim();
      if (!typed) {
        toast("Host client not paired", ["code must be the one kvb-orchestrator-connections --code prints"], false);
        return;
      }
      button.disabled = true;
      const paired = await pairHost(typed, host.after);
      button.disabled = false;
      if (paired) {
        code.value = "";
        await refreshAccount();
      }
    });
    const pinned = Connections.sealingKey(accountDom.view, globalThis.localStorage);
    return h("div", {class: "account-host", "data-paired": String(Boolean(host.paired))},
      h("p", {}, host.paired ? "Host client paired · fingerprint " : "No host client is paired: no secret can be sent yet.", host.paired ? h("code", {}, host.fingerprint) : null),
      host.paired && pinned.error ? h("p", {class: "account-pin-warning", role: "alert"}, pinned.error) : null, form);
  }

  /**
   * @param {Object} pending the OpenProject sign-in the host client holds pending: /api/connections pending.
   * @param {Function} after takes true once the confirmation was queued, false once the sign-in was cancelled.
   * @returns {Element} "Logged in as <login>. Is this your account?", the login with every character outside printable
   * ASCII shown as its code point, with Cancel, which signs nothing and has the host client discard the tokens, and
   * Confirm, which signs the account item the page builds from exactly what it shows; the hub refuses it once its
   * state differs, the passkey signs no other item, and the host client asks OpenProject again and activates the
   * tokens only for that account.
   */
  function accountConfirm(pending, after) {
    const item = {kind: "connect-account", service: "openproject", url: pending.url, client_id: pending.client_id, account: pending.account, nonce: pending.nonce};
    const shown = Connections.visible(item.account);
    const buttons = [];
    const settle = async (run) => {
      buttons.forEach((button) => { button.disabled = true; });
      try {
        await run();
      } finally {
        buttons.forEach((button) => { button.disabled = false; });
      }
    };
    const cancel = async () => {
      const result = await sendJson("/api/connect/openproject/account/cancel", {nonce: item.nonce});
      toast(result.ok ? "OpenProject sign-in cancelled" : "OpenProject sign-in not cancelled", result.ok && result.data ? [result.data.message] : fail(result), result.ok);
      if (result.ok) {
        await after(false);
      }
    };
    const confirm = async () => {
      const fields = {service: item.service, url: item.url, client_id: item.client_id, account: item.account, nonce: item.nonce};
      const done = await signedConnection("/api/connect/openproject/account/sign", "/api/connect/openproject/account", fields, fields, `OpenProject account ${shown} at ${Connections.visible(item.url)}`, [item]);
      if (!done.error) {
        toast("OpenProject account confirmed", [done.data.message], true);
        await after(true);
      }
    };
    buttons.push(h("button", {type: "button", class: "btn small soft", "data-confirm": "cancel", title: "Not my account: the host client discards this sign-in; nothing is signed", on: {click: () => settle(cancel)}}, "Cancel"),
      h("button", {type: "button", class: "btn small primary", "data-confirm": "confirm", title: "My account: your passkey signs it", on: {click: () => settle(confirm)}}, "Confirm 🔑"));
    return h("div", {class: "account-confirm", role: "alert", "data-nonce": item.nonce}, h("p", {}, `Logged in as ${shown}. Is this your account?`), h("div", {class: "acct-actions"}, ...buttons));
  }

  async function retryAccount() {
    if (accountDom) {
      accountDom.error = "";
      drawAccount();
      await refreshAccount();
    }
  }

  function drawAccount() {
    const dom = accountDom;
    if (!dom || dom.sheet) {
      return;
    }
    const failed = dom.error ? h("div", {class: "account-error", role: "alert"}, h("p", {}, `Your connections could not be read. ${dom.error}`),
      Connections.advice(dom.error) ? h("p", {class: "muted"}, Connections.advice(dom.error)) : null, btn("Retry", "btn small", retryAccount)) : null;
    const pending = dom.view && dom.view.pending ? accountConfirm(dom.view.pending, refreshAccount) : null;
    dom.body.replaceChildren(...(failed ? [failed] : []), hostRow(), ...(pending ? [pending] : []), serviceRows(), agentLoginSection(), h("p", {class: "muted account-foot"}, "Your keys stay in the Secret Service of this computer; the hub never shows them."));
  }

  async function refreshAccount() {
    const dom = accountDom;
    if (!dom) {
      return;
    }
    const read = await readConnections();
    if (accountDom !== dom) {
      return;
    }
    dom.view = read.view || dom.view;
    dom.error = read.error || "";
    drawAccount();
  }

  /**
   * @param {string} name the field's key in the open sheet; one element per key lives as long as the sheet, so Back
   * and the poll keep what was typed.
   * @param {Function} make builds the element the first time.
   * @returns {HTMLElement} the sheet's field of that name.
   */
  function sheetField(name, make) {
    const fields = accountDom.sheet.fields;
    fields[name] = fields[name] || make();
    return fields[name];
  }

  function serviceSheet(service) {
    accountDom.sheet = {service, trail: [], fields: {}, url: "", since: 0, patient: false, timer: 0};
    sheetStep(Connections.FIRST[service]);
  }

  function sheetStep(step) {
    accountDom.sheet.trail.push(step);
    drawSheet();
  }

  function sheetClose() {
    if (accountDom && accountDom.sheet) {
      window.clearTimeout(accountDom.sheet.timer);
      accountDom.sheet = null;
      drawAccount();
    }
  }

  function sheetBack() {
    const sheet = accountDom.sheet;
    window.clearTimeout(sheet.timer);
    sheet.trail.pop();
    if (sheet.trail.length) {
      drawSheet();
    } else {
      sheetClose();
    }
  }

  function drawSheet() {
    const sheet = accountDom.sheet;
    const step = sheet.trail[sheet.trail.length - 1];
    const [, label, glyph] = Connections.ROWS.find(([id]) => id === sheet.service);
    const back = h("button", {type: "button", class: "btn small ghost acct-back", title: sheet.trail.length > 1 ? "Back to the previous step" : "Back to your services", on: {click: sheetBack}}, "‹ Back");
    accountDom.body.replaceChildren(h("section", {class: "acct-sheet", "data-sheet": sheet.service, "data-step": step, "aria-label": `Set up ${label}`},
      h("div", {class: "acct-nav"}, back, h("h3", {}, icon(glyph), ` ${label}`)), h("div", {class: "acct-error", role: "alert"}), stepView(sheet.service, step)));
  }

  /**
   * @param {string} reason why the step failed, "" to clear it.
   * Shows the reason with its fix in plain words above the step.
   */
  function sheetError(reason) {
    const box = accountDom && accountDom.body.querySelector(".acct-error");
    if (box) {
      const fix = Connections.advice(reason);
      box.replaceChildren(...(reason ? [h("p", {}, fix || reason), fix ? h("p", {class: "muted"}, reason) : null] : []));
    }
  }

  /**
   * @param {string} href the exact external page.
   * @param {string} label what the link says.
   * @returns {HTMLAnchorElement} a link that opens href in a new tab, never with this page as its opener.
   */
  const newTab = (href, label) => h("a", {class: "btn small acct-link", href, target: "_blank", rel: "noopener noreferrer", title: `${label}: opens ${href} in a new tab`}, icon("bi-box-arrow-up-right"), ` ${label}`);

  /**
   * @param {string} name what the step form is, its data-connect.
   * @param {Array<Node>} parts the step's lines and fields.
   * @param {string} submit the submit button's words.
   * @param {Function} run takes the submit; resolves to an error text or "" when the step moved on.
   * @returns {HTMLFormElement} the step form; the browser's own validation is off, run() says what to fix.
   */
  function stepForm(name, parts, submit, run) {
    const button = h("button", {type: "submit", class: "btn acct-primary"}, submit);
    const form = h("form", {class: "connect-form acct-form", "data-connect": name, novalidate: true}, ...parts, button);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      sheetError("");
      button.disabled = true;
      try {
        sheetError(await run());
      } finally {
        button.disabled = false;
      }
    });
    return form;
  }

  const labelled = (words, field) => h("label", {class: "acct-label"}, words, field);

  function serverStep(service) {
    const sheet = accountDom.sheet;
    const matrix = service === "matrix";
    const field = sheetField("server", () => h("input", {class: "field", type: "url", name: "url", inputmode: "url", autocomplete: "off", spellcheck: "false",
      value: matrix ? Connections.MATRIX_HOMESERVER : "", placeholder: matrix ? "matrix.example" : "openproject.example", "aria-label": matrix ? "Matrix homeserver" : "OpenProject address",
      "data-history": `connect-${service}`}));
    return stepForm(`${service}-server`, [h("p", {}, matrix ? "Which Matrix server is yours?" : "What is the address of your OpenProject?"), labelled(matrix ? "Homeserver" : "Address", field)], "Next ›", async () => {
      const url = Connections.address(field.value);
      if (!Connections.secure(url)) {
        return "url must be an https base";
      }
      field.value = url;
      sheet.url = url;
      sheetStep(matrix ? "way" : "signin");
      return "";
    });
  }

  /**
   * @param {string} service the service the setup was sent for.
   * @param {boolean} patient true for an OAuth sign-in still being authorized in another tab.
   */
  function sheetSent(service, patient) {
    Object.assign(accountDom.sheet, {since: nowSeconds(), patient});
    sheetStep("test");
  }

  /**
   * @param {string} service matrix, openproject or github.
   * @param {string} label the passkey prompt's subject.
   * @param {HTMLInputElement} field the token field; emptied once sent or refused.
   * @returns {Promise<string>} "" once the hub queued the token for the host client, else why not.
   */
  async function sendToken(service, label, field) {
    const token = field.value.trim();
    if (!token) {
      return "token must be pasted";
    }
    const url = service === "github" ? Connections.GITHUB_URL : accountDom.sheet.url;
    const host = Connections.sealingKey(accountDom.view, globalThis.localStorage);
    if (host.error) {
      return host.error;
    }
    const nonce = Connections.drawNonce();
    const sealed = await Connections.seal(host.seal, token, Connections.secretPurpose(nonce));
    const fields = {service, url, nonce, digest: await Connections.sealedDigest(sealed)};
    field.value = "";
    const item = {kind: "connect", service, method: "token", url, credential: fields.digest, nonce};
    const done = await signedConnection("/api/connect/token/sign", "/api/connect/token", fields, {...fields, sealed}, label, [item]);
    if (done.error) {
      return done.error;
    }
    sheetSent(service, false);
    return "";
  }

  const secretField = (name, label, autocomplete) => h("input", {class: "field", type: "password", name, required: true, autocomplete, spellcheck: "false", "aria-label": label, "data-no-history": "password"});

  function matrixWay() {
    return h("div", {class: "acct-choices"}, h("p", {}, "How do you want to connect?"),
      h("button", {type: "button", class: "btn acct-primary", "data-way": "token", title: "Copy the access token Element shows and paste it", on: {click: () => sheetStep("token")}}, "Paste an access token from Element"),
      h("button", {type: "button", class: "btn soft", "data-way": "login", title: "Sign in once; only the access token is kept", on: {click: () => sheetStep("login")}}, "Sign in with user name and password"));
  }

  function matrixToken() {
    const field = sheetField("token", () => secretField("token", "Matrix access token", "off"));
    return stepForm("matrix-token", [h("ol", {class: "acct-steps"},
      h("li", {}, newTab(Connections.elementUrl(accountDom.sheet.url), "Open Element")),
      h("li", {}, `In Element go to ${Connections.ELEMENT_PATH} and copy the token.`),
      h("li", {}, labelled("Paste it here", field)))], "Connect", () => sendToken("matrix", "Matrix access token", field));
  }

  function matrixLogin() {
    const user = sheetField("user", () => h("input", {class: "field", type: "text", name: "user", autocomplete: "username", spellcheck: "false", placeholder: "kevin", "aria-label": "Matrix user name", "data-history": "matrix-user"}));
    const password = sheetField("password", () => secretField("password", "Matrix password", "current-password"));
    return stepForm("matrix-login", [labelled("User name", user), labelled("Password", password),
      h("p", {class: "muted"}, "Your password is used once to sign in; only the access token is kept, in the Secret Service.")], "Sign in", async () => {
      const name = user.value.trim();
      const secret = password.value;
      if (!name || !secret) {
        return "account must be a Matrix user name";
      }
      const url = accountDom.sheet.url;
      const host = Connections.sealingKey(accountDom.view, globalThis.localStorage);
      if (host.error) {
        return host.error;
      }
      const nonce = Connections.drawNonce();
      const sealed = await Connections.seal(host.seal, secret, Connections.secretPurpose(nonce));
      const fields = {url, user: name, nonce, digest: await Connections.sealedDigest(sealed)};
      password.value = "";
      const item = {kind: "connect", service: "matrix", method: "password", url, credential: fields.digest, nonce, account: name};
      const done = await signedConnection("/api/connect/matrix/login/sign", "/api/connect/matrix/login", fields, {...fields, sealed}, `Matrix sign-in of ${name}`, [item]);
      if (done.error) {
        return done.error;
      }
      sheetSent("matrix", false);
      return "";
    });
  }

  function openprojectSignin() {
    const sheet = accountDom.sheet;
    const client = sheetField("client", () => h("input", {class: "field", type: "text", name: "client_id", value: Connections.OAUTH_CLIENT, autocomplete: "off", spellcheck: "false", "aria-label": "OAuth client id", "data-no-history": "a client id is typed once"}));
    const redirect = accountDom.view ? accountDom.view.redirect : "";
    const advanced = h("details", {class: "acct-advanced"}, h("summary", {}, "Advanced"), labelled("OAuth client id", client), redirect ? h("p", {class: "muted"}, `Redirect URI of the OAuth application: ${redirect}`) : null);
    const form = stepForm("openproject-oauth", [h("p", {}, "Sign in with your OpenProject account; a new tab asks you to allow the hub.")], "Sign in with OpenProject", async () => {
      const host = Connections.sealingKey(accountDom.view, globalThis.localStorage);
      if (host.error) {
        return host.error;
      }
      const nonce = Connections.drawNonce();
      const flow = await Connections.pkce();
      const fields = {url: sheet.url, client_id: client.value.trim(), nonce, challenge: flow.challenge};
      const verifier = await Connections.seal(host.seal, flow.verifier, Connections.verifierPurpose(nonce));
      const item = {kind: "connect", service: "openproject", method: "oauth", url: fields.url, credential: fields.client_id, nonce, challenge: flow.challenge};
      const done = await signedConnection("/api/connect/openproject/oauth/sign", "/api/connect/openproject/oauth", fields, {...fields, verifier}, "OpenProject sign-in", [item]);
      if (done.error) {
        return done.error;
      }
      sheet.authorize = done.data.authorize;
      window.open(done.data.authorize, "_blank", "noopener");
      sheetSent("openproject", true);
      return "";
    });
    form.querySelector("button[type=submit]").title = "Connect with OAuth: your passkey signs the start, OpenProject asks you to allow the hub in a new tab";
    return h("div", {}, form, advanced,
      h("button", {type: "button", class: "btn small ghost acct-other", "data-way": "token", title: "Connect with token: paste an API token from your OpenProject account", on: {click: () => sheetStep("token")}}, "Use an API token instead"));
  }

  function openprojectToken() {
    const field = sheetField("token", () => secretField("token", "OpenProject API token", "off"));
    return stepForm("openproject-token", [h("ol", {class: "acct-steps"},
      h("li", {}, newTab(Connections.tokenPage(accountDom.sheet.url), "Open your access tokens")),
      h("li", {}, "Create an API token there and copy it."),
      h("li", {}, labelled("Paste it here", field)))], "Connect with token", () => sendToken("openproject", "OpenProject API token", field));
  }

  function githubCreate() {
    return h("div", {class: "acct-choices"}, h("ol", {class: "acct-steps"},
      h("li", {}, newTab(Connections.GITHUB_TOKEN_PAGE, "Create a token")),
      h("li", {}, "Under Repository permissions choose:", h("ul", {class: "acct-permissions"}, Connections.GITHUB_PERMISSIONS.map(([name, access]) => h("li", {"data-permission": name}, h("strong", {}, name), `: ${access}`)))),
      h("li", {}, "Generate the token and copy it.")),
    h("button", {type: "button", class: "btn acct-primary", title: "Next: paste the token", on: {click: () => sheetStep("paste")}}, "I copied it ›"));
  }

  function githubPaste() {
    const field = sheetField("token", () => secretField("token", "GitHub token", "off"));
    return stepForm("github-token", [labelled("Paste your GitHub token", field)], "Connect", () => sendToken("github", "GitHub token", field));
  }

  function gravatarEmail() {
    const field = sheetField("email", () => h("input", {class: "field", type: "email", name: "email", value: accountDom.view ? accountDom.view.gravatar : "", placeholder: "you@example.org", "data-no-history": "an e-mail is typed once", "aria-label": "Gravatar e-mail"}));
    return stepForm("gravatar", [h("p", {}, "Which e-mail has your Gravatar picture? The hub asks Gravatar for its sha256 only."), labelled("E-mail", field)], "Save", async () => {
      const fields = {email: field.value.trim()};
      const done = await signedConnection("/api/humans/operator/sign", "/api/humans/operator", fields, fields, "Gravatar e-mail", [{kind: "gravatar", email: fields.email}]);
      if (done.error) {
        return done.error;
      }
      toast("Gravatar e-mail: saved", ["The picture arrives with the next avatars run."], true);
      sheetClose();
      await refreshAccount();
      return "";
    });
  }

  /**
   * @param {string} service the service being tested.
   * @param {HTMLElement} out where the verdict goes.
   * Asks the hub every Connections.TEST_EVERY ms until Connections.verdict() decides; a closed sheet stops it.
   */
  async function runTest(service, out) {
    const sheet = accountDom && accountDom.sheet;
    if (!sheet) {
      return;
    }
    window.clearTimeout(sheet.timer);
    const read = await readConnections();
    if (!accountDom || accountDom.sheet !== sheet) {
      return;
    }
    accountDom.view = read.view || accountDom.view;
    const pending = service === "openproject" && read.view ? read.view.pending : null;
    if (pending) {
      out.dataset.state = "confirm";
      out.replaceChildren(accountConfirm(pending, async (confirmed) => {
        if (confirmed) {
          await runTest(service, out);
        } else {
          sheetClose();
          await refreshAccount();
        }
      }));
      return;
    }
    const found = Connections.verdict(service, read.view || null, sheet.since, nowSeconds(), sheet.patient);
    const fix = found.state === "fail" ? Connections.advice(found.text) : "";
    out.dataset.state = found.state;
    out.replaceChildren(pill({ok: "connected", wait: "testing", fail: "not connected"}[found.state], {ok: "ok", wait: "neutral", fail: "bad"}[found.state]), " ", found.text,
      fix ? h("p", {}, fix) : null, found.state === "wait" && sheet.authorize ? h("p", {class: "muted"}, "No tab opened? ", newTab(sheet.authorize, "Open OpenProject to allow")) : null);
    if (found.state === "wait") {
      sheet.timer = window.setTimeout(() => runTest(service, out), Connections.TEST_EVERY);
    }
  }

  function testStep(service) {
    const out = h("div", {class: "acct-test", "aria-live": "polite", "data-state": "wait"}, "Testing …");
    window.setTimeout(() => runTest(service, out), 0);
    return h("div", {}, h("p", {}, "Sent. The host client of this computer stores it in the Secret Service and tests it."), out,
      h("div", {class: "acct-actions"}, h("button", {type: "button", class: "btn small soft", title: "Test again now", on: {click: () => runTest(service, out)}}, "Test again"),
        h("button", {type: "button", class: "btn small acct-done", title: "Back to your services", on: {click: async () => {
          sheetClose();
          await refreshAccount();
        }}}, "Done")));
  }

  /**
   * @param {string} service a service of Connections.ROWS.
   * @param {string} step a step of its sheet.
   * @returns {HTMLElement} the one step shown.
   */
  function stepView(service, step) {
    const views = {
      "matrix:server": () => serverStep("matrix"), "matrix:way": matrixWay, "matrix:token": matrixToken, "matrix:login": matrixLogin,
      "openproject:server": () => serverStep("openproject"), "openproject:signin": openprojectSignin, "openproject:token": openprojectToken,
      "github:create": githubCreate, "github:paste": githubPaste, "gravatar:email": gravatarEmail,
    };
    return step === "test" ? testStep(service) : views[`${service}:${step}`]();
  }

  /**
   * @param {Function} [anchor] gives the element the popover points at.
   * The rows draw at once from what the hub knows; the read fills them, a failed read shows its reason and Retry.
   */
  async function openAccount(anchor) {
    const body = h("div", {class: "popup-body account-connections", "aria-live": "polite"});
    const timer = window.setInterval(refreshAccount, Connections.POLL);
    openPopup("Account", [popupHead(ringedFace(HUMAN, true), "Account", h("span", {class: "muted"}, "Your services")), body, callerSheet()], anchor, () => {
      window.clearInterval(timer);
      if (accountDom && accountDom.timer === timer) {
        window.clearTimeout(accountDom.sheet ? accountDom.sheet.timer : 0);
        accountDom = null;
      }
    });
    accountDom = {body, timer, view: null, error: "", sheet: null};
    drawAccount();
    await refreshAccount();
  }
