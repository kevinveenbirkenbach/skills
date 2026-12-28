import {spawn} from "node:child_process";
import {mkdtempSync, writeFileSync} from "node:fs";
import {createServer} from "node:net";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {WAITS, connect, dial, discard, missing, place, readPlan, report, stepWaits} from "./driver.mjs";

// Args: <firefox binary> <plan.json>; the plan lists steps {width, height, url, until, wait, keys, drag, probe, shot,
// gesture} and an optional init like cdp.mjs.
// Prints {results, errors, missing, late} like cdp.mjs, errors being every JavaScript error the page logged.
const {binary, plan} = readPlan();
const profile = mkdtempSync(join(tmpdir(), "bidi-"));
writeFileSync(join(profile, "user.js"), ['user_pref("media.navigator.streams.fake", true);', 'user_pref("media.navigator.permission.disabled", true);', 'user_pref("media.volume_scale", "0.0");', 'user_pref("webgl.force-enabled", true);', 'user_pref("dom.disable_window_flip", false);', ""].join("\n"));
const KEYS = {Enter: "", Tab: "", ArrowLeft: "", ArrowRight: ""};
const port = await new Promise((resolve) => {
  const probe = createServer().listen(0, "127.0.0.1", () => {
    const {port: free} = probe.address();
    probe.close(() => resolve(free));
  });
});
// Trip-wire: Firefox still starts "crashreporter --ping-cleanup", which ignores MOZ_CRASHREPORTER_DISABLE and can dump core.<pid> into its cwd; the throwaway profile takes it.
const browser = spawn(binary, ["--headless", "--no-remote", "--profile", profile, "--remote-debugging-port", String(port), "about:blank"], {cwd: profile, stdio: ["ignore", "ignore", "pipe"], env: {...process.env, MOZ_CRASHREPORTER_DISABLE: "1"}});

const errors = [];
const results = [];
const late = [];
const absent = [];
try {
  const socket = await dial(browser, /WebDriver BiDi listening on (ws:\/\/\S+)/, "/session", 60000);
  const call = connect(socket, browser, "BiDi", (data) => (data.type === "error" ? new Error(`${data.error}: ${data.message}`) : null), (data) => {
    if (data.method === "log.entryAdded" && data.params.level === "error" && data.params.type === "javascript") {
      errors.push(data.params.text);
    }
  });
  const send = (method, params) => call({method, params});
  await send("session.new", {capabilities: {alwaysMatch: {acceptInsecureCerts: true}}});
  await send("session.subscribe", {events: ["log.entryAdded"]});
  await send("script.addPreloadScript", {functionDeclaration: `() => {\n${WAITS}\n}`});
  if (plan.init) {
    await send("script.addPreloadScript", {functionDeclaration: plan.init});
  }
  const {contexts} = await send("browsingContext.getTree", {});
  const context = contexts[0].context;
  const evaluate = async (expression) => {
    const answer = await send("script.evaluate", {expression: `(async () => JSON.stringify(await (${expression})))()`, target: {context}, awaitPromise: true, resultOwnership: "none"});
    if (answer.type !== "success") {
      throw new Error(answer.exceptionDetails.text);
    }
    return JSON.parse(answer.result.value);
  };
  const waits = stepWaits(evaluate);
  for (const [index, step] of plan.steps.entries()) {
    await send("browsingContext.setViewport", {context, viewport: {width: step.width, height: step.height}});
    try {
      if (step.url) {
        await send("browsingContext.navigate", {context, url: step.url, wait: "complete"});
      }
      await waits.ready(step);
    } catch (error) {
      absent.push(...(await waits.ended(place(index, step), error)));
      break;
    }
    for (const key of step.keys || []) {
      await send("input.performActions", {context, actions: [{type: "key", id: "keyboard", actions: [{type: "keyDown", value: KEYS[key]}, {type: "keyUp", value: KEYS[key]}]}]});
      await waits.rest();
    }
    if (step.drag) {
      const [[x0, y0], [x1, y1]] = step.drag;
      const moves = [{type: "pointerMove", x: x0, y: y0}, {type: "pointerDown", button: 0}, {type: "pointerMove", x: x1, y: y1}, {type: "pointerUp", button: 0}];
      await send("input.performActions", {context, actions: [{type: "pointer", id: "mouse", parameters: {pointerType: "mouse"}, actions: moves}]});
      await waits.rest();
    }
    if (step.hover) {
      const [x, y] = step.hover;
      await send("input.performActions", {context, actions: [{type: "pointer", id: "mouse", parameters: {pointerType: "mouse"}, actions: [{type: "pointerMove", x, y}]}]});
      await waits.rest();
    }
    let value = null;
    if (step.probe) {
      const answer = await send("script.evaluate", {expression: `(async () => JSON.stringify(await ${step.probe}))()`, target: {context}, awaitPromise: true, resultOwnership: "none", userActivation: Boolean(step.gesture)});
      value = answer.type === "success" ? JSON.parse(answer.result.value) : {error: answer.exceptionDetails.text};
      absent.push(...[answer.type !== "success" && missing(value.error)].filter(Boolean).map((sentence) => `${place(index, step)}: ${sentence}`));
    }
    if (step.shot) {
      const {data} = await send("browsingContext.captureScreenshot", {context});
      writeFileSync(step.shot, Buffer.from(data, "base64"));
    }
    results.push(value);
    late.push(...(await waits.late(place(index, step))));
    if (absent.length) {
      break;
    }
  }
  await send("browser.close", {}).catch(() => null);
} finally {
  await discard(browser, profile);
}
report({results, errors, missing: absent, late});
