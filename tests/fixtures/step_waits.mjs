import {connect, missing, opened, place, reach, stepWaits} from "../e2e/driver.mjs";

const cases = {
  async replacedDocument() {
    let left = 2;
    const waits = stepWaits(async () => {
      left -= 1;
      if (left >= 0) {
        throw new Error("Execution context was destroyed.");
      }
      return "rested";
    });
    return waits.rest();
  },
  async readySteps() {
    const told = [];
    for (const step of [{url: "/"}, {url: "/", until: ["the deck", "deck()"]}, {until: ["the deck", "deck()"], drag: [[0, 0], [1, 1]]}, {keys: ["Tab"]}, {wait: 0, keys: ["Tab"]}, {probe: "1"}]) {
      const asked = [];
      await stepWaits(async (expression) => asked.push(expression.includes("deck()") ? "until" : "rest")).ready(step);
      told.push(asked);
    }
    return told;
  },
  async failedSentences() {
    return ["Error: the tile did not come within 80 ms\n    at need", "TypeError: row is null"].map(missing);
  },
  async askedOnce() {
    let asked = 0;
    const waits = stepWaits(async () => {
      asked += 1;
      throw new Error("the context menu did not come within 80 ms");
    });
    const said = await waits.ready({until: ["the context menu", "menu()"]}).catch((error) => error.message);
    return [asked, said];
  },
  async noDocument() {
    const births = [7, new Error("no context"), 9];
    const born = async () => {
      const next = births.shift();
      if (next instanceof Error) {
        throw next;
      }
      return next;
    };
    await opened("/#stream", born, 7, 5000);
    births.push(new Error("no context"), ...Array(99).fill(7));
    const cured = await opened("/#stream", born, 7, 60).catch((error) => error.message);
    births.splice(0, births.length, ...Array(99).fill(new Error("browser exited with 139")));
    return [cured, await opened("/#stream", born, 7, 60).catch((error) => error.message)];
  },
  async goneBrowser() {
    const heard = {};
    const call = connect({send: () => null}, {on: (name, act) => Object.assign(heard, {[name]: act})}, "CDP", () => null, () => null);
    const told = (method) => Promise.race([call({method}).catch((error) => error.message), new Promise((resolve) => setTimeout(resolve, 2000, "no answer"))]);
    const waiting = told("Page.navigate");
    heard.exit(139);
    const all = [await waiting, await told("Runtime.evaluate")];
    console.log(JSON.stringify(all));
    process.exit(0);
  },
  async endedEarly() {
    const error = new Error("Error: the deck did not come within 80 ms\n    at need");
    const open = stepWaits(async () => ["the page still had open after 30000 ms: GET /api/match"]);
    const dead = stepWaits(async () => {
      throw new Error("browser exited with 139");
    });
    return [await open.ended("step 1", error), await dead.ended("step 1", error)];
  },
  async walkByTab() {
    let presses = 0;
    const tab = async () => {
      presses += 1;
    };
    await reach("#third", async () => presses === 3, tab, 3);
    return [presses, await reach("#gone", async () => false, tab, 4).catch((error) => error.message), presses];
  },
  async lateSentence() {
    const waits = stepWaits(async () => ["a tile stayed null for 80 ms"]);
    return waits.late(place(1, {url: "http://hub/#stream"}));
  },
};
console.log(JSON.stringify(await cases[process.argv[2]]()));
