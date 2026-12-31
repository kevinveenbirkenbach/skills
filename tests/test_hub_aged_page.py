from __future__ import annotations

import json
import shutil
import subprocess
import unittest

from hub_support import HUB

PROBE = r"""
const fs = require("fs");
const vm = require("vm");
const out = {notices: 0, asked: 0, refused: 0, reloads: 0};
const context = vm.createContext({
  ui: {}, state: {page: "app.1.js"}, window: {location: {reload: () => { out.reloads += 1; }}, navigator: {}},
  h: (tag, attrs) => attrs, notice: (spec) => { out.notices += 1; out.stays = spec.timer === 0; spec.body.on.click(); },
  toast: () => { out.refused += 1; }, fail: () => [], sendJson: async () => { out.asked += 1; return {ok: false}; },
});
for (const file of process.argv.slice(1)) vm.runInContext(fs.readFileSync(file, "utf8"), context);
const sign = async () => {
  await context.signedProof("/api/sign", {}, "Release", () => true, []);
  await context.signedRule("/api/rules/sign", {}, "Rule", {}, () => true);
};
(async () => {
  context.noteAge({page: "app.1.js"});
  await sign();
  const same = {...out};
  context.noteAge({page: "app.2.js"});
  context.noteAge({page: "app.2.js"});
  await sign();
  console.log(JSON.stringify([same, out]));
})();
"""


@unittest.skipUnless(shutil.which("node"), "no node")
class TestAgedPage(unittest.TestCase):
    def test_a_page_older_than_the_hub_says_so_once_and_signs_neither_a_card_nor_a_rule(self):
        files = [str(HUB / "templates" / name) for name in ("page-passkey.js", "page-load.js")]
        done = subprocess.run(["node", "-e", PROBE, *files], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr[-600:])
        same, aged = json.loads(done.stdout)
        self.assertEqual(same, {"notices": 0, "asked": 2, "refused": 0, "reloads": 0})
        self.assertEqual(aged, {"notices": 1, "asked": 2, "refused": 2, "reloads": 1, "stays": True})


if __name__ == "__main__":
    unittest.main()
