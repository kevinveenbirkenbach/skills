import {spawn} from "node:child_process";
import {mkdtempSync, writeFileSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {WAITS, connect, dial, discard, middleOf, missing, opened, place, reach, readPlan, report, stepWaits} from "./driver.mjs";

/**
 * @param binary the browser, the first argument
 * @param plan plan.json, the second argument: steps {width, height, url, until, wait, keys, drag, probe, shot, media, paper, gesture},
 * paper showing the page as the printer gets it, until being [what, expression]: the step goes on once the expression holds in the page and fails with what else; without
 * it a step with a url goes on once the page is at rest (rest() of page_waits.mjs), as every step does before and after an
 * input; wait being a number of milliseconds in place of both, 0 for a probe that waits by itself, keys being real key presses
 * (the names of KEYS or a small letter, each with an optional Shift+ before it) on the focused element before the probe, tabTo a CSS
 * selector: real Tab presses, at most TAB_LIMIT, until the focused element matches it, before the keys, click a CSS
 * selector: a real left click on the middle of that element (middleOf()) before the keys, menu the same with the right
 * button, drag
 * [[x, y], [x, y]] a real left mouse drag between two viewport points after the keys, or the text of an expression that
 * returns them, twice the same point being a click, and gesture running the probe with a
 * user activation like a click; an optional init, the text of a function every new document runs before its own scripts,
 * and an optional authenticator {credentialId, privateKey, rpId}: base64 id and PKCS#8 key of a passkey the page may sign
 * with
 * @returns {results, errors, missing, late} on stdout: one probe value per step, every uncaught page exception, the
 * sentence of the wait, the load or the walk by Tab that ended the plan, also on stderr beside exit code 1, and one of every
 * other wait that ended without what it waited for
 */
const {binary, plan} = readPlan();
const profile = mkdtempSync(join(tmpdir(), "cdp-"));
// --no-sandbox: the agent sandbox already forbids the user namespaces Chromium's own sandbox needs.
// --enable-unsafe-swiftshader: without a GPU, headless Chromium gives WebGL only through SwiftShader, which it no longer enables by itself.
// --ignore-certificate-errors: the https station fixtures use a throwaway self-signed certificate.
const flags = ["--headless", "--no-sandbox", "--disable-gpu", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-certificate-errors", "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", "--mute-audio", "--no-first-run", "--no-default-browser-check", "--hide-scrollbars", `--user-data-dir=${profile}`, "--remote-debugging-port=0", "about:blank"];
const browser = spawn(binary, flags, {stdio: ["ignore", "ignore", "pipe"]});
const KEYS = {Enter: [13, "\r"], Tab: [9, ""], f: [70, "f"], ArrowLeft: [37, ""], ArrowRight: [39, ""], ArrowUp: [38, ""], ArrowDown: [40, ""], Escape: [27, ""], Home: [36, ""], End: [35, ""], PageUp: [33, ""], PageDown: [34, ""], v: [86, "v"], Space: [32, " "], ContextMenu: [93, ""], ",": [188, ","], ".": [190, "."], z: [90, "z"]};
const SHIFT = 8;
const TAB_LIMIT = 120;
const LOAD_MS = 30000;

const errors = [];
const results = [];
const late = [];
const absent = [];
try {
  const socket = await dial(browser, /DevTools listening on (ws:\/\/\S+)/, "", 30000);
  const call = connect(socket, browser, "CDP", (data) => (data.error ? new Error(JSON.stringify(data.error)) : null), (data) => {
    if (data.method === "Runtime.exceptionThrown") {
      const details = data.params.exceptionDetails;
      errors.push(details.exception ? details.exception.description : details.text);
    }
  });
  const send = (method, params, sessionId) => call({method, params, ...(sessionId ? {sessionId} : {})});
  const {targetId} = await send("Target.createTarget", {url: "about:blank"});
  const {sessionId} = await send("Target.attachToTarget", {targetId, flatten: true});
  const page = (method, params) => send(method, params, sessionId);
  await page("Runtime.enable", {});
  await page("Page.enable", {});
  await page("Page.addScriptToEvaluateOnNewDocument", {source: WAITS});
  if (plan.init) {
    await page("Page.addScriptToEvaluateOnNewDocument", {source: `(${plan.init})();`});
  }
  const thrown = ({exception, text}) => (exception ? exception.description : text);
  const evaluate = async (expression) => {
    const {result, exceptionDetails} = await page("Runtime.evaluate", {expression, awaitPromise: true, returnByValue: true});
    if (exceptionDetails) {
      throw new Error(thrown(exceptionDetails));
    }
    return result.value;
  };
  const waits = stepWaits(evaluate);
  const born = () => evaluate("window.performance.timeOrigin");
  const open = async (url) => {
    const before = await born().catch(() => null);
    const {loaderId} = await page("Page.navigate", {url});
    if (loaderId) {
      await opened(url, born, before, LOAD_MS);
    }
  };
  const press = async (chord) => {
    const shift = chord.startsWith("Shift+");
    const name = shift ? chord.slice(6) : chord;
    const [code, typed] = KEYS[name] || (/^[a-z]$/.test(name) ? [name.toUpperCase().charCodeAt(0), name] : []);
    const text = shift ? typed.toUpperCase() : typed;
    const pressed = {key: text && text !== "\r" ? text : name, code: name.length === 1 ? `Key${name.toUpperCase()}` : name, windowsVirtualKeyCode: code, modifiers: shift ? SHIFT : 0};
    await page("Input.dispatchKeyEvent", {type: "keyDown", ...pressed, text});
    await page("Input.dispatchKeyEvent", {type: "keyUp", ...pressed});
  };
  const mouse = async ([x0, y0], [x1, y1]) => {
    await page("Input.dispatchMouseEvent", {type: "mouseMoved", x: x0, y: y0});
    await page("Input.dispatchMouseEvent", {type: "mousePressed", x: x0, y: y0, button: "left", buttons: 1, clickCount: 1});
    await page("Input.dispatchMouseEvent", {type: "mouseMoved", x: x1, y: y1, button: "left", buttons: 1});
    await page("Input.dispatchMouseEvent", {type: "mouseReleased", x: x1, y: y1, button: "left", buttons: 0, clickCount: 1});
    await waits.rest();
  };
  const tab = async () => {
    await press("Tab");
    await evaluate("window.e2eWaits ? window.e2eWaits.painted(1) : true");
  };
  if (plan.authenticator) {
    await page("WebAuthn.enable", {enableUI: false});
    const {authenticatorId} = await page("WebAuthn.addVirtualAuthenticator", {options: {protocol: "ctap2", transport: "internal", hasResidentKey: true, hasUserVerification: true, isUserVerified: true, automaticPresenceSimulation: true}});
    await page("WebAuthn.addCredential", {authenticatorId, credential: {signCount: 0, ...plan.authenticator, isResidentCredential: false}});
  }
  for (const [index, step] of plan.steps.entries()) {
    await page("Emulation.setDeviceMetricsOverride", {width: step.width, height: step.height, deviceScaleFactor: 1, mobile: false});
    await page("Emulation.setEmulatedMedia", {media: step.paper ? "print" : "", features: step.media || []});
    if ((step.media || []).some((feature) => feature.name === "prefers-reduced-motion" && feature.value === "reduce")) {
      const motion = step.follow === false ? "always" : "system";
      await page("Page.addScriptToEvaluateOnNewDocument", {source: `localStorage.setItem("kvb-orchestrator.motion", JSON.stringify("${motion}")); localStorage.setItem("kvb-orchestrator.motion-hint", "true");`});
    }
    try {
      if (step.url) {
        await open(step.url);
      }
      await waits.ready(step);
      if (step.tabTo) {
        await reach(step.tabTo, () => evaluate(`Boolean(document.activeElement && document.activeElement.matches(${JSON.stringify(step.tabTo)}))`), tab, TAB_LIMIT);
      }
      if (step.click) {
        const middle = await evaluate(`(${middleOf})(${JSON.stringify(step.click)})`);
        await mouse(middle, middle);
      }
      if (step.menu) {
        const [x, y] = await evaluate(`(${middleOf})(${JSON.stringify(step.menu)})`);
        await page("Input.dispatchMouseEvent", {type: "mouseMoved", x, y});
        await page("Input.dispatchMouseEvent", {type: "mousePressed", x, y, button: "right", buttons: 2, clickCount: 1});
        await page("Input.dispatchMouseEvent", {type: "mouseReleased", x, y, button: "right", buttons: 0, clickCount: 1});
        await waits.rest();
      }
    } catch (error) {
      absent.push(...(await waits.ended(place(index, step), error)));
      break;
    }
    for (const key of step.keys || []) {
      await press(key);
      await waits.rest();
    }
    if (step.type) {
      await page("Input.insertText", {text: step.type});
      await waits.rest();
    }
    if (step.drag) {
      await mouse(...(typeof step.drag === "string" ? await evaluate(step.drag) : step.drag));
    }
    if (step.hover) {
      const [x, y] = step.hover;
      await page("Input.dispatchMouseEvent", {type: "mouseMoved", x, y});
      await waits.rest();
    }
    let value = null;
    if (step.probe) {
      const {result, exceptionDetails} = await page("Runtime.evaluate", {expression: step.probe, awaitPromise: true, returnByValue: true, userGesture: Boolean(step.gesture)});
      value = exceptionDetails ? {error: thrown(exceptionDetails)} : result.value;
      absent.push(...[exceptionDetails && missing(thrown(exceptionDetails))].filter(Boolean).map((sentence) => `${place(index, step)}: ${sentence}`));
    }
    if (step.shot) {
      const {data} = await page("Page.captureScreenshot", {format: "png"});
      writeFileSync(step.shot, Buffer.from(data, "base64"));
    }
    results.push(value);
    late.push(...(await waits.late(place(index, step))));
    if (absent.length) {
      break;
    }
  }
} finally {
  await discard(browser, profile);
}
report({results, errors, missing: absent, late});
