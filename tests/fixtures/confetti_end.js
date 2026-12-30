const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const [land, fade] = process.argv.slice(2).map(Number);
const MAX = 1000;
const time = {now: 500};
const began = time.now;
const past = () => time.now - began;
const page = {
  until: async (check, ms) => {
    const end = time.now + ms;
    while (time.now < end) {
      if (check()) {
        return true;
      }
      time.now += 20;
    }
    return null;
  },
  gaps: () => (past() >= land ? [0, 1] : [0, -300]), resting: () => (past() >= land ? 1 : 0), rain: () => (past() >= land + fade ? null : {}),
};
const file = path.join(__dirname, "..", "e2e", "probes", "confetti_end.js");
vm.runInNewContext(`(${fs.readFileSync(file, "utf8")})`, {performance: {now: () => time.now}, Math})({began, max: MAX}, page).then((found) => console.log(JSON.stringify(found)));
