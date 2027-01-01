  const RP_ID = "localhost";
  const ALGORITHMS = [-7, -8, -257];
  const onLocalhost = () => window.location.hostname === RP_ID;
  const localUrl = () => `http://${RP_ID}:${window.location.port}${window.location.pathname}${window.location.hash}`;
  const b64url = (buffer) => btoa(String.fromCharCode(...new Uint8Array(buffer))).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  const unb64url = (text) => Uint8Array.from(atob(text.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(text.length / 4) * 4, "=")), (char) => char.charCodeAt(0));
  const localLink = () => h("a", {href: localUrl()}, localUrl());
  const KEEPASSXC_LOCALHOST = "KeePassXC refuses passkeys on http://localhost until “Allow using localhost with passkeys” is checked in KeePassXC under Tools → Settings → Browser Integration → Advanced; the database must be unlocked. Otherwise KeePassXC-Browser reports “Passkeys request canceled.” and Chrome opens its own passkey dialog.";

  async function assertion(prepared, label, items) {
    if (!onLocalhost()) {
      toast(`${label}: not signed`, [`The passkey signs only under ${localUrl()}`], false);
      return null;
    }
    if (!prepared.credentials.length) {
      toast(`${label}: not signed`, ["No passkey pinned: Settings → Register passkey"], false);
      return null;
    }
    const challenge = await challengeOf(prepared.payload);
    if (challenge === null || challenge !== prepared.challenge) {
      toast(`${label}: not signed`, [`${SIGNED_ELSE} (${challenge === null ? "payload cannot be canonicalised" : "challenge differs"})`], false);
      return null;
    }
    if (ui.aged) {
      toast(`${label}: not signed`, [AGED_PAGE], false);
      return null;
    }
    const prompt = notice({title: "Passkey signs", lines: [promptText(label, prepared, items)], tone: "wait", into: document.body, cls: "passkey-prompt", attrs: {id: "passkey-prompt", "aria-live": "polite"}, hint: "Close: hides this hint; the passkey dialog stays open"});
    try {
      const credential = await navigator.credentials.get({publicKey: {
        challenge: unb64url(challenge),
        rpId: RP_ID,
        allowCredentials: prepared.credentials.map((id) => ({type: "public-key", id: unb64url(id)})),
        userVerification: "preferred",
        timeout: 120000,
      }});
      const answer = credential.response;
      return {id: b64url(credential.rawId), clientDataJSON: b64url(answer.clientDataJSON), authenticatorData: b64url(answer.authenticatorData), signature: b64url(answer.signature)};
    } catch (error) {
      toast(`${label}: not signed`, [`${(error && error.name) || error}: KeePassXC locked or canceled; nothing was sent.`], false);
      return null;
    } finally {
      closeNotice(prompt);
    }
  }

  let signing = false;
  const SIGNED_ELSE = "The hub asked to sign something else.";
  const AGED_PAGE = "This page is older than the hub, so it signs nothing. Reload it: decided cards and notes stay, other forms you have not sent do not.";
  const PLAIN_DECIMAL = 1e-4;
  const hexOf = (buffer) => Array.from(new Uint8Array(buffer), (byte) => byte.toString(16).padStart(2, "0")).join("");

  /**
   * @param {*} value texts, integers, decimals from 1e-4 on, booleans, null, lists and objects of them.
   * @returns {string} the canonical JSON client/signing.py canonical() writes: keys sorted, no spaces, every character
   * outside printable ASCII escaped as a lower-case \\u escape, a decimal in the shortest plain form both write;
   * anything else throws, so it is never signed.
   */
  function canonical(value) {
    if (value === null || typeof value === "boolean") {
      return JSON.stringify(value);
    }
    if (typeof value === "number" && Number.isSafeInteger(value)) {
      return String(value);
    }
    if (typeof value === "number" && Number.isFinite(value) && !Number.isInteger(value) && Math.abs(value) >= PLAIN_DECIMAL) {
      return String(value);
    }
    if (typeof value === "string") {
      return JSON.stringify(value).replace(/[^\x20-\x7e]/g, (unit) => `\\u${unit.charCodeAt(0).toString(16).padStart(4, "0")}`);
    }
    if (Array.isArray(value)) {
      return `[${value.map(canonical).join(",")}]`;
    }
    if (value && typeof value === "object") {
      return `{${Object.keys(value).sort().map((key) => `${canonical(key)}:${canonical(value[key])}`).join(",")}}`;
    }
    throw new TypeError("a signed item holds texts, integers, decimals from 1e-4 on, booleans, null, lists and objects only");
  }

  /**
   * @param {Object} item an item as the hub hashes it.
   * @returns {Promise<string>} the sha256 hex of its canonical JSON: client/signing.py item_hash().
   */
  async function itemHash(item) {
    return textDigest(canonical(item));
  }

  /**
   * @param {Object} payload the payload the hub asks the passkey to sign.
   * @returns {Promise<string|null>} its WebAuthn challenge as client/signing.py challenge() derives it, the base64url
   * sha256 of its canonical JSON; null for a payload canonical() refuses. The passkey signs only this challenge, never
   * the one the hub sent beside the payload.
   */
  async function challengeOf(payload) {
    try {
      return b64url(await globalThis.crypto.subtle.digest("SHA-256", new TextEncoder().encode(canonical(payload))));
    } catch {
      return null;
    }
  }

  /**
   * @param {Object} payload the approval payload the hub asks the passkey to sign.
   * @param {Array<Object>|null} items the items this page showed and means to sign.
   * @returns {Promise<string>} "" when the payload lists exactly their hashes, sorted and once each, as
   * client/signing.py approval_payload() writes them; else the reason it is refused (a payload of any other kind or any
   * other list is refused): the item kinds the page computed whose hash the payload lacks ("page adds") and how many
   * hashes the payload lists that no page item has ("hub adds"; a hash names no kind). Never a value.
   */
  async function askedWhy(payload, items) {
    if (!Array.isArray(items) || !items.length) {
      return "the page computed no items";
    }
    if (!payload || payload.kind !== "approve" || !Array.isArray(payload.items)) {
      return "payload is not an approval";
    }
    let hashes;
    let own;
    try {
      own = await Promise.all(items.map(itemHash));
      hashes = [...new Set(own)].sort();
    } catch {
      return "a page item cannot be hashed";
    }
    if (payload.items.length === hashes.length && payload.items.every((hash, index) => hash === hashes[index])) {
      return "";
    }
    const pageAdds = [...new Set(items.filter((item, index) => !payload.items.includes(own[index])).map((item) => item.kind))];
    const hubAdds = payload.items.filter((hash) => !hashes.includes(hash)).length;
    return `page adds [${pageAdds.join(", ")}]; hub adds ${hubAdds} hash(es)`;
  }

  /**
   * @param {Object} payload as askedWhy() takes it.
   * @param {Array<Object>|null} items as askedWhy() takes it.
   * @returns {Promise<boolean>} whether askedWhy() finds nothing to refuse.
   */
  async function asksExactly(payload, items) {
    return (await askedWhy(payload, items)) === "";
  }

  /**
   * @param {string} text a text the hub digests (records.digest()).
   * @returns {Promise<string>} the sha256 hex of its UTF-8 bytes.
   */
  async function textDigest(text) {
    return hexOf(await globalThis.crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)));
  }

  const recordings = new Map();

  /**
   * @param {ArrayBuffer} wav a recording this page made (wavOf()), before it is uploaded.
   * @returns {Promise<string>} the sha256 hex of its bytes, which the hub's upload answer must repeat.
   */
  async function wavDigest(wav) {
    return hexOf(await globalThis.crypto.subtle.digest("SHA-256", wav));
  }

  /**
   * @param {string} note the id the hub gave the uploaded recording.
   * @param {string} digest wavDigest() of the bytes this page recorded and sent.
   */
  function rememberRecording(note, digest) {
    recordings.set(note, digest);
  }

  /**
   * @param {Array<Object>} messages radio messages as /api/messages/sign takes them: to, text, upload, class, voice.
   * @returns {Array<Object>} their message items as messaging.composed() builds them, the voice digest the one of the
   * bytes this page recorded (rememberRecording()); a recording this page did not make gets an empty digest, which no hub
   * payload lists, so it is never signed.
   */
  function messageItems(messages) {
    return messages.map((message) => {
      const to = message.to === SignItems.EVERYONE ? message.to : SignItems.pyStrip(message.to);
      const voiceSha256 = message.voice ? recordings.get(message.voice) || "" : "";
      return SignItems.items.message(to, message.class, SignItems.pyStrip(message.text), message.upload, message.voice, voiceSha256);
    });
  }

  /**
   * @param {Function} derive a function of the sign route's answer giving the items, for the two flows 239 documents:
   * the host pairing and the passkey-off switch, whose hub-supplied part cannot change what is approved.
   * @returns {Object} the marker prove() takes in place of page-computed items.
   */
  const answerBound = (derive) => Object.freeze({answerBound: derive});
  const pageComputed = (expected) => Array.isArray(expected) || Boolean(expected && typeof expected.answerBound === "function");

  /**
   * @param {string|Function} label the prompt's subject, or an async function of the sign route's answer (null when
   * there is none) that names it, so the prompt can show what the answer carries.
   * @param {Array<Object>|Object} expected the items the page computed from what it showed ([] when it signs nothing),
   * or answerBound() for a documented exception; the passkey signs only a payload listing exactly their hashes, else
   * the page says SIGNED_ELSE. Anything else throws before the hub is asked or the passkey opens.
   */
  async function prove(path, fields, label, handled, expected) {
    if (!pageComputed(expected)) {
      throw new TypeError(`${path}: the passkey signs only items the page computed from what it showed`);
    }
    const result = await sendJson(path, fields);
    const named = typeof label === "function" ? await label(result.ok ? result.data : null) : label;
    if (!result.ok || !result.data) {
      if (!handled || !handled(result)) {
        toast(`${named}: not possible`, fail(result), false);
      }
      return null;
    }
    if (result.data.payload === null) {
      return {proof: null};
    }
    const items = Array.isArray(expected) ? expected : expected.answerBound(result.data);
    const refusal = await askedWhy(result.data.payload, items);
    if (refusal) {
      toast(`${named}: not signed`, [`${SIGNED_ELSE} (${refusal})`], false);
      return null;
    }
    const signed = await assertion(result.data, named, items);
    return signed ? {proof: {payload: result.data.payload, assertion: signed}} : null;
  }

  async function exclusive(label, run) {
    if (ui.aged) {
      toast("Not signed", [AGED_PAGE], false);
      return null;
    }
    if (signing) {
      toast(`${typeof label === "function" ? "Passkey signature" : label}: not signed`, ["Another passkey signature is still open: finish or cancel it first; nothing was sent."], false);
      return null;
    }
    signing = true;
    try {
      return await run();
    } finally {
      signing = false;
    }
  }

  function signedProof(path, fields, label, handled, expected) {
    if (!pageComputed(expected)) {
      return Promise.reject(new TypeError(`${path}: the passkey signs only items the page computed from what it showed`));
    }
    return exclusive(label, () => prove(path, fields, label, handled, expected));
  }

  /**
   * @param {Array<Object>} entries the /api/sign entries the page shows.
   * @param {Array<Object>} expected the items the page computed from them with SignItems, mirroring the hub's builder.
   */
  function proofFor(entries, label, handled, expected) {
    return signedProof("/api/sign", {items: entries}, label, handled, expected);
  }

  /**
   * @param {string} path the route that offers the rule payload: /api/rules/sign or a rule request's sign route.
   * @param {Object} fields what the route takes.
   * @param {string} label the prompt's subject.
   * @param {Object} draft the rule fields the page showed (SignItems.rule()); the passkey signs only a payload that is
   * exactly that rule under the fresh id the hub offers, else the page says SIGNED_ELSE.
   * @param {Function} [handled] takes a refused answer the caller shows itself.
   * @returns {Promise<{rule: Object, assertion: Object}|null>} the signed rule, null when nothing was signed.
   */
  function signedRule(path, fields, label, draft, handled) {
    if (!draft || typeof draft !== "object" || Array.isArray(draft)) {
      return Promise.reject(new TypeError(`${path}: the passkey signs only a rule the page computed from what it showed`));
    }
    return exclusive(label, async () => {
      const prepared = await sendJson(path, fields);
      if (!prepared.ok || !prepared.data) {
        if (!handled || !handled(prepared)) {
          toast(`${label}: not possible`, fail(prepared), false);
        }
        return null;
      }
      if (!SignItems.ruleAsked(prepared.data.payload, draft, canonical)) {
        toast(`${label}: not signed`, [SIGNED_ELSE], false);
        return null;
      }
      const signed = await assertion(prepared.data, label, []);
      return signed ? {rule: prepared.data.payload, assertion: signed} : null;
    });
  }

  async function registerPasskey(output) {
    if (!onLocalhost()) {
      output.replaceChildren(h("p", {class: "muted"}, "not registered: WebAuthn needs the domain ", localLink()));
      return;
    }
    try {
      const credential = await navigator.credentials.create({publicKey: {
        rp: {id: RP_ID, name: "Orchestrator"},
        user: {id: crypto.getRandomValues(new Uint8Array(16)), name: "operator", displayName: "Orchestrator Operator"},
        challenge: crypto.getRandomValues(new Uint8Array(32)),
        pubKeyCredParams: ALGORITHMS.map((alg) => ({type: "public-key", alg})),
        attestation: "none",
        authenticatorSelection: {residentKey: "preferred", userVerification: "preferred"},
        timeout: 120000,
      }});
      const answer = credential.response;
      const blob = b64url(new TextEncoder().encode(JSON.stringify({id: b64url(credential.rawId), attestationObject: b64url(answer.attestationObject), clientDataJSON: b64url(answer.clientDataJSON)})));
      const command = `python3 ~/.local/share/kvb-orchestrator/client/approval.py pin --port ${window.location.port} --approvers ~/.config/kvb-orchestrator/approvers.json --credential '${blob}'`;
      output.replaceChildren(
        h("p", {class: "muted"}, "Run this command in the host's terminal, outside any sandbox; only then does the passkey apply. The hub never pins by itself."),
        h("div", {class: "command"}, commandChip(command), copyButton(command)),
        h("label", {}, "Credential", h("textarea", {class: "field", readonly: true, rows: 3, "data-no-history": "read-only credential to copy"}, blob)));
    } catch (error) {
      output.replaceChildren(h("p", {class: "muted"}, `not registered: ${(error && error.name) || error}`), h("p", {class: "muted"}, KEEPASSXC_LOCALHOST));
    }
  }

  /**
   * @param {boolean} off true switches passkey signing off, which the passkey signs; false switches it on again
   * without a signature.
   */
  async function switchSigning(off) {
    const label = off ? "Passkey signing off" : "Passkey signing on";
    let fields = {passkey: off ? "off" : "on"};
    if (off) {
      const after = state.signing && state.signing.after;
      if (!Number.isSafeInteger(after)) {
        toast(`${label}: not signed`, [SIGNED_ELSE], false);
        return;
      }
      const signed = await signedProof("/api/signing/sign", {passkey: "off"}, `${label} after switch-on #${after}`, undefined, [{kind: "passkey-signing", passkey: "off", after}]);
      if (!signed) {
        return;
      }
      fields = {...fields, proof: signed.proof};
    }
    const result = await sendJson("/api/signing", fields);
    if (!result.ok || !result.data) {
      toast(`${label} failed`, fail(result), false);
      return;
    }
    toast(`${label}: done`, off ? [result.data.warning] : [], true);
    await load();
  }

  function signingSwitch() {
    const off = Boolean(state.signing && state.signing.passkey === "off");
    const text = off ? state.signing.warning : `Passkey signing is on: every signed decision asks for the passkey. Switching it off is itself signed, audited and shown as a warning until it is on again.${Number.isSafeInteger(state.signing && state.signing.after) ? ` The switch-off signs switch-on #${state.signing.after}.` : ""}`;
    return h("div", {class: "signing-switch", "data-signing": off ? "off" : "on"},
      h("p", {class: off ? "signing-warning" : "muted"}, text),
      btn(off ? "Switch passkey signing on" : "Switch passkey signing off …", off ? "btn small primary" : "btn small soft", () => switchSigning(!off)));
  }

  async function signOut() {
    const result = await sendJson("/api/sso/logout", {});
    if (!result.ok) {
      toast("Not signed out", fail(result), false);
      return;
    }
    window.sessionStorage.removeItem("kvb-session");
    forgetDrafts();
    window.location.assign("/");
  }

  async function drawSso() {
    const result = await getJson("/api/sso");
    const view = result.ok && result.data && result.data.name ? result.data : null;
    const chip = document.getElementById("sso-user");
    chip.hidden = !view;
    chip.replaceChildren(...(view ? [h("span", {title: `Signed in through SSO as ${view.name}`}, revealed(view.name)), iconBtn("bi-box-arrow-right", "Sign out", "btn small ghost", signOut, "Sign out: ends this browser's session")] : []));
  }

  function passkeySection() {
    const output = h("div", {class: "mini", "aria-live": "polite"});
    const keys = state.approvers.length
      ? h("ul", {class: "mini"}, state.approvers.map((key) => h("li", {}, pill(key.alg, "ok"), " ", h("code", {title: key.id}, `${key.id.slice(0, 16)}…`))))
      : h("p", {class: "muted"}, "No passkey pinned: runner, hook and commit skills refuse every grant.");
    return h("section", {}, h("h3", {}, "Passkey"),
      h("p", {class: "muted"}, "A passkey in KeePassXC signs grants of asks, reviews and operator commands; runner, hook and commit skills check the signature themselves against the pinned keys."),
      keys,
      h("p", {class: "muted"}, KEEPASSXC_LOCALHOST),
      onLocalhost() ? null : h("p", {class: "muted"}, "WebAuthn needs the domain: ", localLink()),
      h("div", {}, btn("Register passkey", "btn small soft", () => registerPasskey(output))),
      output,
      signingSwitch());
  }
