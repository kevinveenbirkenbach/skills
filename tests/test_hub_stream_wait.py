"""The Stream stops waiting on a hub that does not answer, and a swapped list never shows a null child as text."""

from __future__ import annotations

import json
import subprocess
import unittest

from hub_support import HUB

TEMPLATES = HUB / "templates"
PROBE = r"""
const fs = require("fs");
const vm = require("vm");
const dir = process.argv[1];
const read = (name) => fs.readFileSync(`${dir}/${name}`, "utf8");
class El {
  constructor() { this.children = []; }
  replaceChildren(...nodes) { this.children = nodes; }
}
(async () => {
  const swap = vm.createContext({El, document: {}, window: {getSelection: () => null}, Node: El, Intl, Element: El});
  for (const name of ["page-dom.js", "page-keep.js"]) vm.runInContext(read(name), swap);
  const box = new El();
  const kept = new El();
  await swap.fadeSwap(box, [kept, null, undefined]);
  const list = new El();
  const stream = {key: null, events: [], entries: [], last: 0, sessions: {}, busy: false, again: false, dom: null, error: "", tag: ""};
  const waited = [];
  const context = {
    El, STREAM_KEEP: 10, STREAM_WAIT: 20, stream, ui: {screen: "stream", offline: false},
    AbortSignal: {timeout: (ms) => { waited.push(ms); return "signal"; }},
    windowKey: () => "w", windowQuery: () => "from=0", filterQuery: () => "kinds=radio",
    fetch: async (url, options) => { throw Object.assign(new Error("slow"), {name: options.signal === "signal" ? "TimeoutError" : "Other"}); },
  };
  vm.runInNewContext(`${read("page-stream.js")}\ndrawStream = () => {};`, context);
  await context.fetchEvents();
  console.log(JSON.stringify({children: box.children.length, kept: box.children[0] === kept, waited, error: stream.error, busy: stream.busy, offline: context.ui.offline}));
})();
"""


class TestStreamWait(unittest.TestCase):
    def test_a_slow_hub_ends_the_loading_with_an_error_and_null_children_are_dropped(self):
        done = subprocess.run(["node", "-e", PROBE, str(TEMPLATES)], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        found = json.loads(done.stdout)
        self.assertEqual((found["children"], found["kept"], found["waited"]), (1, True, [20000]), found)
        self.assertEqual((found["error"], found["busy"], found["offline"]), ("The hub did not answer within 20 s; the next poll asks again.", False, False), found)


if __name__ == "__main__":
    unittest.main()
