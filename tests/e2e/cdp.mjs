import {spawn} from "node:child_process";
import {mkdtempSync, rmSync, writeFileSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {connect, readPlan} from "./driver.mjs";

// Args: <chromium binary> <plan.json>; the plan lists steps {width, height, url, wait, keys, drag, probe, shot, media, gesture},
// keys being real key presses (the names of KEYS, each with an optional Shift+ before it) on the focused element before the probe,
// tabTo a CSS selector: real Tab presses, at most TAB_LIMIT, until the focused element matches it, before the keys, drag
// [[x, y], [x, y]] a real left mouse drag between two viewport points after the keys, and gesture running the probe with a
// user activation like a click, an optional init, the text of a function every new document runs before its own scripts,
// and an optional authenticator {credentialId, privateKey, rpId}: base64 id and PKCS#8 key of a passkey the page may sign with.
// Prints {results, errors}: one probe value per step and every uncaught page exception.
const {binary, plan} = readPlan();
const profile = mkdtempSync(join(tmpdir(), "cdp-"));
// --no-sandbox: the agent sandbox already forbids the user namespaces Chromium's own sandbox needs.
// --enable-unsafe-swiftshader: without a GPU, headless Chromium gives WebGL only through SwiftShader, which it no longer enables by itself.
// --ignore-certificate-errors: the https station fixtures use a throwaway self-signed certificate.
const flags = ["--headless", "--no-sandbox", "--disable-gpu", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-certificate-errors", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--mute-audio", "--no-first-run", "--no-default-browser-check", "--hide-scrollbars", `--user-data-dir=${profile}`, "--remote-debugging-port=0", "about:blank"];
const browser = spawn(binary, flags, {stdio: ["ignore", "ignore", "pipe"]});
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const KEYS = {Enter: [13, "\r"], Tab: [9, ""], ArrowLeft: [37, ""], ArrowRight: [39, ""], ArrowUp: [38, ""], ArrowDown: [40, ""], Escape: [27, ""], Home: [36, ""], End: [35, ""], PageUp: [33, ""], PageDown: [34, ""], v: [86, "v"]};
const SHIFT = 8;
const TAB_LIMIT = 120;

const address = await new Promise((resolve, reject) => {
  let text = "";
  const timer = setTimeout(() => reject(new Error(`no DevTools address: ${text.slice(-500)}`)), 30000);
  browser.stderr.on("data", (chunk) => {
    text += chunk;
    const found = /DevTools listening on (ws:\/\/\S+)/.exec(text);
    if (found) {
      clearTimeout(timer);
      resolve(found[1]);
    }
  });
  browser.on("exit", (code) => reject(new Error(`browser exited with ${code}: ${text.slice(-500)}`)));
});

const socket = new WebSocket(address);
await new Promise((resolve, reject) => {
  socket.onopen = resolve;
  socket.onerror = reject;
});
const errors = [];
const call = connect(socket, browser, "CDP",(data) => (data.error ? new Error(JSON.stringify(data.error)) : null), (data) => {
  if (data.method === "Runtime.exceptionThrown") {
    const details = data.params.exceptionDetails;
    errors.push(details.exception ? details.exception.description : details.text);
  }
});
const send = (method, params, sessionId) => call({method, params, ...(sessionId ? {sessionId} : {})});

const results = [];
try {
  const {targetId} = await send("Target.createTarget", {url: "about:blank"});
  const {sessionId} = await send("Target.attachToTarget", {targetId, flatten: true});
  const page = (method, params) => send(method, params, sessionId);
  await page("Runtime.enable", {});
  if (plan.init) {
    await page("Page.enable", {});
    await page("Page.addScriptToEvaluateOnNewDocument", {source: `(${plan.init})();`});
  }
  if (plan.authenticator) {
    await page("WebAuthn.enable", {enableUI: false});
    const {authenticatorId} = await page("WebAuthn.addVirtualAuthenticator", {options: {protocol: "ctap2", transport: "internal", hasResidentKey: true, hasUserVerification: true, isUserVerified: true, automaticPresenceSimulation: true}});
    await page("WebAuthn.addCredential", {authenticatorId, credential: {signCount: 0, ...plan.authenticator, isResidentCredential: false}});
  }
  for (const step of plan.steps) {
    await page("Emulation.setDeviceMetricsOverride", {width: step.width, height: step.height, deviceScaleFactor: 1, mobile: false});
    await page("Emulation.setEmulatedMedia", {features: step.media || []});
    if ((step.media || []).some((feature) => feature.name === "prefers-reduced-motion" && feature.value === "reduce")) {
      await page("Page.enable", {});
      const motion = step.follow === false ? "always" : "system";
      await page("Page.addScriptToEvaluateOnNewDocument", {source: `localStorage.setItem("kvb-orchestrator.motion", JSON.stringify("${motion}")); localStorage.setItem("kvb-orchestrator.motion-hint", "true");`});
    }
    if (step.url) {
      await page("Page.navigate", {url: step.url});
    }
    await sleep(step.wait);
    const press = async (chord) => {
      const shift = chord.startsWith("Shift+");
      const name = shift ? chord.slice(6) : chord;
      const [code, typed] = KEYS[name];
      const text = shift ? typed.toUpperCase() : typed;
      const pressed = {key: text && text !== "\r" ? text : name, code: name.length === 1 ? `Key${name.toUpperCase()}` : name, windowsVirtualKeyCode: code, modifiers: shift ? SHIFT : 0};
      await page("Input.dispatchKeyEvent", {type: "keyDown", ...pressed, text});
      await page("Input.dispatchKeyEvent", {type: "keyUp", ...pressed});
    };
    if (step.tabTo) {
      const reached = async () => (await page("Runtime.evaluate", {expression: `Boolean(document.activeElement && document.activeElement.matches(${JSON.stringify(step.tabTo)}))`, returnByValue: true})).result.value;
      for (let left = TAB_LIMIT; left > 0 && !(await reached()); left -= 1) {
        await press("Tab");
        await sleep(40);
      }
    }
    for (const key of step.keys || []) {
      await press(key);
      await sleep(250);
    }
    if (step.type) {
      await page("Input.insertText", {text: step.type});
      await sleep(250);
    }
    if (step.drag) {
      const [[x0, y0], [x1, y1]] = step.drag;
      await page("Input.dispatchMouseEvent", {type: "mouseMoved", x: x0, y: y0});
      await page("Input.dispatchMouseEvent", {type: "mousePressed", x: x0, y: y0, button: "left", buttons: 1, clickCount: 1});
      await page("Input.dispatchMouseEvent", {type: "mouseMoved", x: x1, y: y1, button: "left", buttons: 1});
      await page("Input.dispatchMouseEvent", {type: "mouseReleased", x: x1, y: y1, button: "left", buttons: 0, clickCount: 1});
      await sleep(250);
    }
    if (step.hover) {
      const [x, y] = step.hover;
      await page("Input.dispatchMouseEvent", {type: "mouseMoved", x, y});
      await sleep(250);
    }
    let value = null;
    if (step.probe) {
      const {result, exceptionDetails} = await page("Runtime.evaluate", {expression: step.probe, awaitPromise: true, returnByValue: true, userGesture: Boolean(step.gesture)});
      value = exceptionDetails ? {error: exceptionDetails.exception ? exceptionDetails.exception.description : exceptionDetails.text} : result.value;
    }
    if (step.shot) {
      const {data} = await page("Page.captureScreenshot", {format: "png"});
      writeFileSync(step.shot, Buffer.from(data, "base64"));
    }
    results.push(value);
  }
} finally {
  socket.close();
  browser.kill();
  rmSync(profile, {recursive: true, force: true, maxRetries: 10, retryDelay: 200});
}
console.log(JSON.stringify({results, errors}));
