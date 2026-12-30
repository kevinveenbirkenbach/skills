const Connections = (() => {
  "use strict";
  const SERVICES = [["matrix", "Matrix", "bi-chat-dots"], ["openproject", "OpenProject", "bi-kanban"], ["github", "GitHub", "bi-github"]];
  const ROWS = [...SERVICES, ["gravatar", "Gravatar", "bi-person-circle"]];
  const POLL = 60000;
  const READ_MS = 8000;
  const TEST_EVERY = 5000;
  const TEST_FOR = 150;
  const OAUTH_FOR = 600;
  const MATRIX_HOMESERVER = "https://matrix.infinito.nexus";
  const ELEMENT_FALLBACK = "https://app.element.io";
  const ELEMENT_PATH = "Settings › Help & About › Access Token";
  const GITHUB_URL = "https://github.com";
  const GITHUB_TOKEN_PAGE = "https://github.com/settings/personal-access-tokens/new";
  const GITHUB_PERMISSIONS = [["Issues", "Read-only"], ["Pull requests", "Read and write"], ["Contents", "Read-only"]];
  const OAUTH_CLIENT = "infinito-hub";
  const FIRST = {matrix: "server", openproject: "server", github: "create", gravatar: "email"};
  const SEAL_INFO = "kvb-orchestrator-seal-v1";
  const HYBRID_INFO = "kvb-orchestrator-seal-v2";
  const SEALED = {1: ["epk", "iv", "ct"], 2: ["epk", "kct", "iv", "ct"]};
  const HYBRID_KEY = /^[A-Za-z0-9_-]{1622}$/u;
  const MLKEM_PUBLIC = 1184;
  const PQ_LIBRARY = "/vendor/noble-post-quantum.js";
  const PQ_GLOBAL = "noblePostQuantum";
  const SCRIPT_NONCE = typeof document === "object" && document.currentScript ? document.currentScript.nonce : "";
  const VERIFIER_PURPOSE = "oauth-verifier";
  const UNPAIRED = "no host client is paired: the page sends no secret until your passkey paired the host client's key";
  const UNPINNED = "This browser has not paired the host client yet: click your picture in the hub, press Link this computer and type the code your terminal shows.";
  const LINK_FIRST = "Link this computer first, step 1 above.";
  const START = "Not set up yet. Press Set up, it takes a few short steps.";
  const KEY_CHANGED = "The host key changed since you paired. Pair again.";
  const PIN_KEY = "kvb-host-pin";
  const SECURE = /^https:\/\/[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?(?::[1-9][0-9]{0,4})?(?:\/[A-Za-z0-9._~-]{1,100}){0,8}$/u;
  const ADVICE = [
    [/no host client is paired|has not paired the host client/u, "Link this computer first: go back to your services and press Link this computer."],
    [/host key changed/u, "This browser was linked with another key. Go back to your services and press Link this computer again."],
    [/is not set up|in the Secret Service|no OpenProject url/u, START],
    [/nonce is unknown, spent or expired/u,"This setup expired or was already sent. Press the button again; your passkey signs a fresh one."],
    [/refused: no valid operator signature/u, "The host client refused an unsigned change. Start this setup again."],
    [/not signed|passkey|KeePassXC/iu, "Your passkey did not sign. Unlock KeePassXC, then try again."],
    [/token must be|no credential/iu, "That does not look like a whole token. Copy it again and paste all of it."],
    [/password must be/iu, "The password holds a character that cannot be sent. Type it again."],
    [/url must be|no https base|homeserver/iu, "Type the address starting with https://, for example https://matrix.example."],
    [/account must be|names no Matrix user/iu, "Type your Matrix user name, for example kevin or @kevin:matrix.example."],
    [/oauth\/token: HTTP/u, "OpenProject ended this sign-in. Press Set up and sign in again."],
    [/M_FORBIDDEN|\/login: HTTP 403/u, "The user name or the password is wrong. Check both and sign in again."],
    [/refused the stored token|M_UNKNOWN_TOKEN|: HTTP 40[13]/u, "The service did not accept the token. Create a new one and paste it."],
    [/has not reported yet|did not report/iu, "The host client has not answered yet. It runs every minute; if this stays, enable kvb-orchestrator-connections.timer."],
    [/no answer within|did not answer|Failed to fetch|NetworkError/iu, "The hub did not answer. Check that it runs, then press Retry."],
  ];

  /**
   * @param {Object} row one service of /api/connections: {connected, account, expiry, reason, method}.
   * @param {number} now the current epoch in seconds.
   * @returns {string} what the popup says of it: connected, the account, the method and how long the credential lasts,
   * or why it is not connected; never a secret, the hub serves none.
   */
  function summary(row, now) {
    if (!row || !row.connected) {
      return row && row.reason ? `Not connected: ${row.reason}` : "Not connected";
    }
    const parts = ["Connected"];
    if (row.account) {
      parts.push(`as ${row.account}`);
    }
    if (row.method === "oauth") {
      parts.push("with OAuth");
    }
    if (typeof row.expiry === "number") {
      const minutes = Math.round((row.expiry - now) / 60);
      parts.push(minutes > 0 ? `· expires in ${minutes} min` : "· expired");
    }
    return parts.join(" ");
  }

  /**
   * @param {Object|null} view /api/connections, null while unread or unreadable.
   * @param {number} now the current epoch in seconds.
   * @param {boolean} failed whether the last read failed.
   * @param {boolean} linked whether sealingKey() gives this browser a key; without one no service can be set up here.
   * @returns {Array<Object>} one row per service of ROWS: {id, label, glyph, connected (null while unknown), state,
   * detail, next, action}; the state is short, next is the one thing to do about a missing connection in plain words,
   * the reason waits in detail for the tooltip and the sheet.
   */
  function rows(view, now, failed, linked) {
    return ROWS.map(([id, label, glyph]) => {
      if (!view) {
        return {id, label, glyph, connected: null, state: failed ? "Unknown" : "Checking …", detail: "", next: "", action: "Set up"};
      }
      if (id === "gravatar") {
        const email = typeof view.gravatar === "string" ? view.gravatar : "";
        return {id, label, glyph, connected: Boolean(email), state: email ? `Picture of ${email}` : "No e-mail yet", detail: "", next: "", action: email ? "Change" : "Set up"};
      }
      const row = view.services && view.services[id] ? view.services[id] : null;
      const connected = Boolean(row && row.connected);
      const detail = row && !connected ? row.reason || "" : "";
      const next = linked ? advice(detail) || detail || START : LINK_FIRST;
      return {id, label, glyph, connected, state: connected ? summary(row, now) : "Not connected", detail, next: connected ? "" : next, action: connected ? "Change" : "Set up"};
    });
  }

  /**
   * @param {string} url what the operator typed.
   * @returns {string} it trimmed and without trailing slashes, the shape the hub's https base check takes.
   */
  function base(url) {
    return String(url || "").trim().replace(/\/+$/u, "");
  }

  /**
   * @param {string} text an address as typed, with or without its scheme.
   * @returns {string} it as an https base: https:// added when no scheme was typed, the host lower-cased.
   */
  function address(text) {
    const typed = base(text);
    if (!typed) {
      return "";
    }
    const full = /^[a-z][a-z0-9+.-]*:\/\//iu.test(typed) ? typed : `https://${typed}`;
    return full.replace(/^([a-z][a-z0-9+.-]*:\/\/)([^/]*)/iu, (_, scheme, host) => `${scheme.toLowerCase()}${host.toLowerCase()}`);
  }

  const secure = (url) => SECURE.test(url);

  /**
   * @param {string} server the Matrix homeserver as an https base.
   * @returns {string} the Element web app of the same domain (matrix.example gives element.example, as the Matrix
   * role of the core repository serves it), the public Element otherwise.
   */
  function elementUrl(server) {
    const found = /^https:\/\/matrix\.([^/:]+)/u.exec(server || "");
    return found ? `https://element.${found[1]}` : ELEMENT_FALLBACK;
  }

  const tokenPage = (url) => `${address(url)}/my/access_tokens`;

  /**
   * @param {Object} result a failed read or send: its status (0 for no answer) and text.
   * @returns {string} its reason in one line: the hub's own text, or why no answer came.
   */
  function failure(result) {
    const text = String((result && result.text) || "").replace(/\s+/gu, " ").trim().slice(0, 240);
    if (!result || !result.status) {
      return `The hub did not answer: ${text || "no answer"}`;
    }
    return `HTTP ${result.status}${text ? `: ${text}` : ""}`;
  }

  /**
   * @param {string} reason a reason the hub, the host client or the browser gave.
   * @returns {string} the fix in plain words, or "" when none is known; the reason itself stays shown beside it.
   */
  function advice(reason) {
    const found = ADVICE.find(([pattern]) => pattern.test(String(reason || "")));
    return found ? found[1] : "";
  }

  /**
   * @param {string} service matrix, openproject or github.
   * @param {Object|null} view /api/connections after the setup was sent, null when unreadable.
   * @param {number} since the epoch in seconds the setup was sent.
   * @param {number} now the current epoch in seconds.
   * @param {boolean} patient true while the operator still authorizes in another tab (OAuth): a report without the
   * connection then means not yet, not failed.
   * @returns {Object} the Test step's verdict, its state ok, wait or fail and its text: ok once the host client reported the
   * service connected after the setup was sent, fail once it reported it not connected (or never reported in time).
   */
  function verdict(service, view, since, now, patient) {
    const row = view && view.services ? view.services[service] : null;
    const fresh = Boolean(view) && typeof view.t === "number" && view.t >= since;
    const late = now - since > (patient ? OAUTH_FOR : TEST_FOR);
    if (row && row.connected && fresh) {
      return {state: "ok", text: summary(row, now)};
    }
    if (fresh && row && !patient) {
      return {state: "fail", text: row.reason || "Not connected"};
    }
    if (late) {
      return {state: "fail", text: row && row.reason ? row.reason : "The host client did not report in time."};
    }
    return {state: "wait", text: "Testing: the host client checks within a minute …"};
  }

  /**
   * @param {Object} sealed what seal() returned.
   * @returns {Promise<string>} the sha256 of its SEALED fields joined by dots ("epk.iv.ct" for v1, "epk.kct.iv.ct" for
   * v2) as lower case hex: the passkey signs this digest of the ciphertext, so the hub holds nothing it could test a
   * guessed secret against.
   */
  async function sealedDigest(sealed) {
    if (!Object.hasOwn(SEALED, sealed.v)) {
      throw new Error(`no sealed secret of version ${sealed.v}`);
    }
    const bytes = await globalThis.crypto.subtle.digest("SHA-256", new TextEncoder().encode(SEALED[sealed.v].map((name) => sealed[name]).join(".")));
    return Array.from(new Uint8Array(bytes), (byte) => byte.toString(16).padStart(2, "0")).join("");
  }

  const b64url = (bytes) => btoa(String.fromCharCode(...new Uint8Array(bytes))).replace(/\+/gu, "-").replace(/\//gu, "_").replace(/=+$/u, "");
  const unb64url = (text) => Uint8Array.from(atob(String(text).replace(/-/gu, "+").replace(/_/gu, "/")), (letter) => letter.charCodeAt(0));

  /**
   * @param {...Uint8Array} parts byte arrays.
   * @returns {Uint8Array} parts one after another.
   */
  function joined(...parts) {
    const out = new Uint8Array(parts.reduce((sum, part) => sum + part.length, 0));
    parts.reduce((at, part) => {
      out.set(part, at);
      return at + part.length;
    }, 0);
    return out;
  }

  const loading = {library: null};

  /**
   * @returns {Promise<Object>} the vendored ML-KEM library PQ_LIBRARY by its global PQ_GLOBAL, loaded once with this
   * script's nonce; rejected when it does not load, and nothing is sealed to a post-quantum key then.
   */
  function postQuantum() {
    if (globalThis[PQ_GLOBAL]) {
      return Promise.resolve(globalThis[PQ_GLOBAL]);
    }
    loading.library = loading.library || new Promise((resolve, reject) => {
      const tag = document.createElement("script");
      tag.src = PQ_LIBRARY;
      tag.nonce = SCRIPT_NONCE;
      tag.addEventListener("load", () => (globalThis[PQ_GLOBAL] ? resolve(globalThis[PQ_GLOBAL]) : reject(new Error(`${PQ_LIBRARY} defined no ${PQ_GLOBAL}`))));
      tag.addEventListener("error", () => {
        loading.library = null;
        reject(new Error(`${PQ_LIBRARY} not loaded`));
      });
      document.head.append(tag);
    });
    return loading.library;
  }

  /**
   * @param {string} host the paired host client's post-quantum sealing key (HYBRID_KEY): base64url of its ML-KEM-768
   * encapsulation key followed by its X25519 public key.
   * @param {string} text the secret.
   * @param {string} purpose what the secret is for; the host client opens it only for the same purpose.
   * @returns {Promise<Object>} {v: 2, epk, kct, iv, ct}: kct an ML-KEM-768 encapsulation to host, epk an ephemeral X25519
   * key; text encrypted with AES-256-GCM under HKDF-SHA256 with an empty salt and info HYBRID_INFO over the ML-KEM shared
   * secret, the X25519 one, kct, epk and the host key, in this order; purpose as additional data. Rejected when either
   * half fails.
   */
  async function hybridSeal(host, text, purpose) {
    const subtle = globalThis.crypto.subtle;
    const encoder = new TextEncoder();
    const library = await postQuantum();
    const key = unb64url(host);
    const recipient = await subtle.importKey("raw", key.slice(MLKEM_PUBLIC), {name: "X25519"}, false, []);
    const ephemeral = await subtle.generateKey({name: "X25519"}, false, ["deriveBits"]);
    const epk = new Uint8Array(await subtle.exportKey("raw", ephemeral.publicKey));
    const classic = new Uint8Array(await subtle.deriveBits({name: "X25519", public: recipient}, ephemeral.privateKey, 256));
    const {cipherText, sharedSecret} = library.ml_kem768.encapsulate(key.slice(0, MLKEM_PUBLIC));
    const material = joined(sharedSecret, classic, cipherText, epk, key);
    const hkdf = await subtle.importKey("raw", material, "HKDF", false, ["deriveKey"]);
    [material, sharedSecret, classic].forEach((secret) => secret.fill(0));
    const aes = await subtle.deriveKey({name: "HKDF", hash: "SHA-256", salt: new Uint8Array(0), info: encoder.encode(HYBRID_INFO)}, hkdf, {name: "AES-GCM", length: 256}, false, ["encrypt"]);
    const iv = globalThis.crypto.getRandomValues(new Uint8Array(12));
    const ct = await subtle.encrypt({name: "AES-GCM", iv, additionalData: encoder.encode(purpose)}, aes, encoder.encode(text));
    return {v: 2, epk: b64url(epk), kct: b64url(cipherText), iv: b64url(iv), ct: b64url(ct)};
  }

  /**
   * @param {string} host the paired host client's sealing key, as /api/connections serves it under host.seal: the
   * public form of a post-quantum key (HYBRID_KEY), or base64url SPKI DER of a P-256 key for a host client paired
   * without one.
   * @param {string} text the secret.
   * @param {string} purpose what the secret is for; the host client opens it only for the same purpose.
   * @returns {Promise<Object>} hybridSeal() for a post-quantum key; else {v: 1, epk, iv, ct}: text encrypted to host with
   * an ephemeral ECDH P-256 key, HKDF-SHA256 (salt the ephemeral point, info SEAL_INFO) and AES-256-GCM, purpose as
   * additional data; the hub cannot open either.
   */
  async function seal(host, text, purpose) {
    if (HYBRID_KEY.test(host)) {
      return hybridSeal(host, text, purpose);
    }
    const subtle = globalThis.crypto.subtle;
    const encoder = new TextEncoder();
    const curve = {name: "ECDH", namedCurve: "P-256"};
    const recipient = await subtle.importKey("spki", unb64url(host), curve, false, []);
    const ephemeral = await subtle.generateKey(curve, false, ["deriveBits"]);
    const epk = new Uint8Array(await subtle.exportKey("raw", ephemeral.publicKey));
    const shared = await subtle.deriveBits({name: "ECDH", public: recipient}, ephemeral.privateKey, 256);
    const hkdf = await subtle.importKey("raw", shared, "HKDF", false, ["deriveKey"]);
    const key = await subtle.deriveKey({name: "HKDF", hash: "SHA-256", salt: epk, info: encoder.encode(SEAL_INFO)}, hkdf, {name: "AES-GCM", length: 256}, false, ["encrypt"]);
    const iv = globalThis.crypto.getRandomValues(new Uint8Array(12));
    const ct = await subtle.encrypt({name: "AES-GCM", iv, additionalData: encoder.encode(purpose)}, key, encoder.encode(text));
    return {v: 1, epk: b64url(epk), iv: b64url(iv), ct: b64url(ct)};
  }

  /**
   * @param {string} sign the host client's signing key, base64url SPKI DER.
   * @param {string} seal its sealing key.
   * @returns {Promise<string>} the first 128 bits of the sha256 of "sign.seal" in groups of four hex digits, as
   * hostkey.fingerprint() and linking.py write it; computed here, never taken from the hub.
   */
  async function hostFingerprint(sign, seal) {
    const bytes = await globalThis.crypto.subtle.digest("SHA-256", new TextEncoder().encode(`${sign}.${seal}`));
    const hex = Array.from(new Uint8Array(bytes), (byte) => byte.toString(16).padStart(2, "0")).join("").slice(0, 32);
    return hex.match(/.{4}/gu).join(" ");
  }

  /**
   * @param {Storage|undefined} store this browser's localStorage, which is per hub origin.
   * @returns {Object|null} {seal, fingerprint}: the host key this browser paired, null for none.
   */
  function storedPin(store) {
    try {
      const pin = JSON.parse(store.getItem(PIN_KEY) || "null");
      return pin && typeof pin.seal === "string" && typeof pin.fingerprint === "string" ? pin : null;
    } catch {
      return null;
    }
  }

  /**
   * @param {Storage} store this browser's localStorage.
   * @param {Object} pin {seal, fingerprint}: the key this browser just paired; it replaces any older pin.
   */
  const pinHost = (store, pin) => store.setItem(PIN_KEY, JSON.stringify({seal: pin.seal, fingerprint: pin.fingerprint}));

  /**
   * @param {Object|null} view /api/connections or /api/principals.
   * @param {Storage|undefined} store this browser's localStorage.
   * @returns {Object} {seal}: the paired host client's sealing key once it is the one this browser
   * pinned when it paired, else {error}: why the page seals nothing: none paired, none pinned in this browser (no trust on
   * first use of hub state), or a key other than the pinned one, which hub state cannot override.
   */
  function sealingKey(view, store) {
    const host = view && view.host;
    if (!host || !host.paired || typeof host.seal !== "string") {
      return {error: UNPAIRED};
    }
    const pin = store ? storedPin(store) : null;
    if (!pin) {
      return {error: UNPINNED};
    }
    return pin.seal === host.seal && pin.fingerprint === host.fingerprint ? {seal: host.seal} : {error: KEY_CHANGED};
  }

  /**
   * @param {string} text a text a service named, such as an account login.
   * @returns {string} it with every character outside printable ASCII written as its code point, \\u followed by the
   * hex in braces, so an invisible or look-alike character shows before the passkey signs it.
   */
  const visible = (text) => Array.from(String(text), (char) => (/^[\x20-\x7e]$/u.test(char) ? char : `\\u{${char.codePointAt(0).toString(16).toUpperCase()}}`)).join("");

  /**
   * @param {string} nonce the setup's nonce.
   * @returns {string} the purpose a pasted token or a typed password is sealed for: bound to its setup.
   */
  const secretPurpose = (nonce) => `secret:${nonce}`;

  /**
   * @returns {string} 32 random bytes as 43 base64url characters: one setup's nonce.
   */
  const drawNonce = () => b64url(globalThis.crypto.getRandomValues(new Uint8Array(32)));

  /**
   * @param {string} nonce the OAuth flow's nonce, which becomes its state.
   * @returns {string} the purpose the PKCE verifier is sealed for: bound to its flow.
   */
  const verifierPurpose = (nonce) => `${VERIFIER_PURPOSE}:${nonce}`;

  /**
   * @returns {Promise<Object>} {verifier, challenge}: a fresh PKCE verifier of 64 base64url characters and its S256
   * challenge; the verifier leaves the page only sealed to the host client.
   */
  async function pkce() {
    const verifier = b64url(globalThis.crypto.getRandomValues(new Uint8Array(48)));
    const challenge = b64url(await globalThis.crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier)));
    return {verifier, challenge};
  }

  return {
    SERVICES, ROWS, POLL, READ_MS, TEST_EVERY, MATRIX_HOMESERVER, ELEMENT_PATH, GITHUB_URL, GITHUB_TOKEN_PAGE, GITHUB_PERMISSIONS, OAUTH_CLIENT, FIRST, UNPAIRED,
    VERIFIER_PURPOSE, summary, rows, base, address, secure, elementUrl, tokenPage, failure, advice, verdict, sealedDigest, seal, hostFingerprint, storedPin, pinHost, sealingKey, visible, UNPINNED, KEY_CHANGED, secretPurpose, verifierPurpose, drawNonce, pkce,
  };
})();
if (typeof module === "object" && module.exports) {
  module.exports = Connections;
}
