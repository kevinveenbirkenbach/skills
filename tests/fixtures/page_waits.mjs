import {performance} from "node:perf_hooks";
import {pageWaits} from "../e2e/page_waits.mjs";
const listeners = [];
const hear = (type, act) => listeners.push([type, act]);
const [answers, refusals] = [new Map(), new Map()];
const window = globalThis.window = {
  performance, location: {origin: "http://hub"}, addEventListener: hear, HTMLScriptElement: class {},
  setTimeout: (...args) => setTimeout(...args), clearTimeout: (id) => clearTimeout(id), clearInterval: (id) => clearInterval(id),
  requestAnimationFrame: (act) => setTimeout(act, 16),
  HTMLCanvasElement: class {
    toBlob(take) {
      setTimeout(() => take("picture"), 120);
    }
  },
  fetch: (url) => new Promise((resolve, reject) => {
    answers.set(url, () => resolve({url: `http://hub${url}`}));
    refusals.set(url, () => reject(new Error("refused")));
  }),
};
const motions = [];
globalThis.document = {readyState: "complete", addEventListener: hear, getAnimations: () => motions, scripts: []};
const scroll = () => listeners.filter(([type]) => type === "scroll").forEach(([, act]) => act());
pageWaits();
const {needWithin, until, untilTurned, rest, restWithin, painted, dwell, late} = window.e2eWaits;
const order = [];
const note = (word) => () => order.push(word);
const thrown = async (act) => {
  try {
    await act();
    return null;
  } catch (error) {
    return error.message;
  }
};

const cases = {
  async restAfterAPicture() {
    new window.HTMLCanvasElement().toBlob(note("taken"));
    await rest();
    order.push("rest");
  },
  async restAfterTheNextAnswer() {
    window.fetch("/api/sign").then(() => {
      order.push("signed");
      window.setTimeout(() => window.fetch("/api/state").then(note("state")), 100);
    });
    setTimeout(() => answers.get("/api/sign")(), 80);
    const slow = setInterval(() => answers.has("/api/state") && (clearInterval(slow), setTimeout(answers.get("/api/state"), 150)), 10);
    const calm = await rest();
    order.push("rest");
    return calm;
  },
  async callsWithoutAHandler() {
    process.on("unhandledRejection", (error) => order.push(`unhandled: ${error.message}`));
    window.fetch("/api/state").catch((error) => order.push(`handled: ${error.message}`));
    window.fetch("/api/match");
    refusals.forEach((refuse) => refuse());
    await rest();
  },
  async restAfterAFade() {
    const started = performance.now();
    const motion = {playState: "running", playbackRate: 1, currentTime: 0, transitionProperty: "opacity", effect: {target: null, getComputedTiming: () => ({endTime: 200})}};
    motion.finished = new Promise((resolve) => setTimeout(() => {
      motions.pop();
      order.push("faded");
      const glide = setInterval(scroll, 5);
      setTimeout(() => {
        clearInterval(glide);
        order.push("scrolled");
      }, 150);
      resolve();
    }, 200));
    motions.push(motion);
    await rest();
    order.push("rest");
  },
  async restAfterAReplacedFade() {
    motions.push({playState: "running", playbackRate: 1, currentTime: 0, transitionProperty: "color", effect: {target: null, getComputedTiming: () => ({endTime: 200})}, finished: new Promise(() => null)});
    setTimeout(() => motions.pop(), 100);
    return restWithin(1500);
  },
  async restBesideAClock() {
    const tick = () => window.setTimeout(tick, 200);
    tick();
    window.setTimeout(note("poll"), 4000);
    motions.push({playState: "running", effect: {target: null, getComputedTiming: () => ({endTime: Infinity})}, finished: new Promise(() => null)});
    const started = performance.now();
    const calm = await rest();
    return [calm, performance.now() - started < 2000];
  },
  async restBesideAPoll() {
    let reads = 0;
    const poll = () => window.fetch("/api/match").then(() => {
      reads += 1;
      window.setTimeout(poll, 60 + reads);
    });
    const hub = setInterval(() => answers.has("/api/match") && answers.get("/api/match")(), 5);
    poll();
    const calm = await restWithin(3000);
    clearInterval(hub);
    return [calm, reads < 8];
  },
  async restBesideAMotionThatBeginsAgain() {
    const fade = () => {
      const motion = {playState: "running", playbackRate: 1, currentTime: 0, transitionProperty: "opacity", effect: {target: null, getComputedTiming: () => ({endTime: 60})}};
      motion.finished = new Promise((resolve) => setTimeout(() => {
        motions.splice(motions.indexOf(motion), 1);
        fade();
        resolve();
      }, 60));
      motions.push(motion);
    };
    fade();
    return restWithin(5000);
  },
  async restInVain() {
    window.fetch("/api/state", {method: "POST"});
    return restWithin(100);
  },
  async needInVain() {
    return [await needWithin(100, "the tile", () => "tile"), await thrown(() => needWithin(100, "the tile of the demo", () => false)), await thrown(() => needWithin(100, "the row", () => null.row))];
  },
  async untilInVain() {
    return until(() => document.missing, 100);
  },
  async lookAfterTheAnswer() {
    let row = null;
    window.fetch("/api/state").then(() => {
      row = "row";
    });
    setTimeout(() => answers.get("/api/state")(), 600);
    return [await needWithin(100, "the row", () => row), late.length];
  },
  async untilWithATurn() {
    let page = 0;
    return untilTurned(() => page === 3 && "third", 2000, async () => {
      page += 1;
    });
  },
  async manyFrames() {
    return [await thrown(() => painted(6)), await thrown(() => painted(7)), await thrown(() => painted(7, "the camera glides"))];
  },
  async dwellWithoutAReason() {
    return [await thrown(() => dwell(10)), await thrown(() => dwell(10, "the countdown itself is shown"))];
  },
};
const found = await cases[process.argv[2]]();
console.log(JSON.stringify({found, order, late}));
process.exit(0);
