from __future__ import annotations

import json
import re
import subprocess
import unittest

from _learned_support import QUEUE_TAB
from hub_support import HUB, QUEUE_PAGES, signing

QUEUE_FILES = tuple(HUB / "templates" / name for name in QUEUE_PAGES)
START_BLOCKS = ("showAsked", "askOverride", "actRefused", "startArrow", "startNow", "queueAct", "queueActionButton", "repaintQueue")
GREEN = 'const look = action.verb === "override" ? "primary" : "ghost";'
WIDGET = "if ([queueTab.home, queueTab.clockTile].some((one) => one && one.isConnected)) {"
START_PROBE = r"""
const vm = require("vm");
const calls = [];
class Node {
  constructor(tag, attrs, children) { Object.assign(this, {tag, attrs, children}); }
  setAttribute(name, value) { this.attrs[name] = value; }
  replaceChildren(...nodes) { this.children = nodes; }
}
const h = (tag, attrs, ...children) => new Node(tag, attrs || {}, children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false));
const sandbox = {
  QueueTab: require(process.argv[2]), h, icon: (name) => h("i", {class: name}), named: (label, hint) => ({"aria-label": label, title: hint || label}),
  START_NOW: {label: "Start now", asked: "Start asked"}, state: {queue_jobs: []}, queueTab: {asked: {}, selected: new Set(), dom: null, home: null}, passkey: true,
  askedOf: () => null,
  proveQueue: async (argvs, label) => { calls.push(["prove", argvs, label]); return sandbox.passkey ? {items: argvs.map((argv) => ({kind: "queue", argv})), proof: {}} : null; },
  sendQueue: async (signed, label) => { calls.push(["send", label]); return {ok: true, data: {jobs: []}}; },
  signQueue: async (argvs, label) => { calls.push(["sign", argvs, label]); return true; },
  load: async () => { calls.push(["load"]); }, toast: (title, lines, good) => calls.push(["toast", title, ...lines, good]),
  drawQueueJobs: () => calls.push(["jobs"]), drawHome: () => calls.push(["home"]),
};
vm.runInNewContext(process.argv[1], sandbox);
const fn = (name) => vm.runInNewContext(name, sandbox);
const nodes = (node, test) => (node instanceof Node ? [...(test(node) ? [node] : []), ...node.children.flatMap((child) => nodes(child, test))] : []);
const item = (split) => nodes(split, (node) => node.attrs.role === "menuitem")[0];
const flush = async () => {
  for (let round = 0; round < 20; round += 1) {
    await new Promise((done) => setImmediate(done));
  }
};
const click = async (node) => {
  calls.length = 0;
  node.attrs.on.click({stopPropagation: () => null, currentTarget: {closest: () => null}});
  await flush();
  return [...calls];
};
const job = (id, extra = {}) => ({id, status: "waiting", override: false, ...extra});
const start = sandbox.QueueTab.ACTIONS.find((action) => action.verb === "override");
const split = (id) => fn("queueActionButton")(start, () => [id], false);
(async () => {
  const out = {};
  sandbox.state.queue_jobs = [job("t-1"), job("t-2", {override: true}), job("t-3", {status: "active"})];
  const one = split("t-1");
  const [main, menu] = one.children;
  out.look = {main: main.attrs.class.split(" "), arrow: nodes(menu, (node) => node.tag === "summary")[0].attrs.class.split(" "), disabled: [main.attrs.disabled || null, main.attrs["aria-disabled"] || null]};
  out.flexible = await click(main);
  out.absolute = await click(item(menu));
  const signed = split("t-2");
  out.signedLook = [signed.children[0].attrs.disabled || null, signed.children[0].attrs["aria-disabled"], item(signed).attrs["aria-disabled"]];
  out.signed = await click(signed.children[0]);
  out.signedArrow = await click(item(signed));
  out.gone = await click(split("t-3").children[0]);
  out.vanished = await click(split("t-9").children[0]);
  sandbox.passkey = false;
  out.canceled = await click(split("t-1").children[0]);
  sandbox.passkey = true;
  sandbox.queueTab.home = {isConnected: true};
  out.widget = await click(split("t-1").children[0]);
  out.widgetGone = await click(split("t-3").children[0]);
  sandbox.queueTab.home = {isConnected: false};
  out.widgetClosed = await click(split("t-3").children[0]);
  sandbox.queueTab.home = null;
  const sheet = fn("startNow")(sandbox.state.queue_jobs[0], sandbox.START_NOW);
  out.sheet = await click(sheet.children[0]);
  out.sheetAsked = sheet.children[0].attrs["data-asked"];
  out.sheetSigned = await click(fn("startNow")(sandbox.state.queue_jobs[1], sandbox.START_NOW).children[0]);
  console.log(JSON.stringify(out));
})();
"""


def start_blocks(source: str) -> str:
    """Args:
        source: the queue page files joined, as they stand or mutated for a negative control.

    Returns:
        Its START_BLOCKS functions, joined.
    """
    parts = []
    for name in START_BLOCKS:
        found = re.search(rf"^  (?:async )?function {name}\(.*?^  }}$", source, re.MULTILINE | re.DOTALL)
        if found is None:
            raise AssertionError(f"{name} not found in {', '.join(QUEUE_PAGES)}")
        parts.append(found.group(0))
    return "\n".join(parts)


def start_probe(source: str) -> dict:
    """Args:
        source: the queue page files joined, as the probe runs them.

    Returns:
        What START_PROBE printed for it.
    """
    done = subprocess.run(["node", "-e", START_PROBE, start_blocks(source), str(QUEUE_TAB)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-3000:])
    return json.loads(done.stdout)


class TestStartNowButtons(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = "\n".join(path.read_text(encoding="utf-8") for path in QUEUE_FILES)
        cls.data = start_probe(cls.source)

    def test_the_green_main_part_of_a_card_starts_its_job_flexible_and_the_arrow_absolute(self):
        look = self.data["look"]
        self.assertIn("primary", look["main"])
        self.assertIn("primary", look["arrow"])
        self.assertEqual(look["disabled"], [None, None])
        self.assertEqual(self.data["flexible"], [["prove", [["override", "t-1", "--mode", "flexible"]], "Start now t-1"], ["jobs"], ["send", "Start now t-1"], ["jobs"], ["load"], ["jobs"]])
        self.assertEqual(self.data["absolute"][0], ["prove", [["override", "t-1", "--mode", "absolute"]], "Start now, absolute t-1"])
        for argv in (["override", "t-1", "--mode", "flexible"], ["override", "t-1", "--mode", "absolute"]):
            self.assertEqual(signing.queue_argv(argv), argv)

    def test_the_main_part_of_the_detail_sheet_starts_flexible_and_takes_the_asked_look(self):
        self.assertEqual(self.data["sheet"], [["prove", [["override", "t-1", "--mode", "flexible"]], "Start now t-1"], ["jobs"], ["send", "Start now t-1"], ["jobs"], ["load"]])
        self.assertEqual(self.data["sheetAsked"], "")

    def test_a_signed_job_looks_disabled_and_a_click_only_toasts_that_it_is_signed(self):
        signed = ["toast", "Start now t-2: not sent", "t-2 already holds a signed Start now: it starts once the live guard and the disk allow; nothing was sent", False]
        self.assertEqual(self.data["signedLook"], [None, "true", "true"])
        self.assertEqual(self.data["signed"], [signed, ["jobs"]])
        self.assertEqual(self.data["signedArrow"], [["toast", "Start now, absolute t-2: not sent", signed[2], False], ["jobs"]])
        self.assertEqual(self.data["sheetSigned"], [signed, ["jobs"]])

    def test_a_job_that_no_longer_waits_toasts_why_and_opens_no_passkey(self):
        for name, job in (("gone", "t-3"), ("vanished", "t-9")):
            with self.subTest(job=job):
                self.assertEqual(self.data[name], [["toast", f"Start now {job}: not sent", f"{job} no longer waits in the queue: it started, finished or left; nothing was sent", False], ["jobs"]])

    def test_a_canceled_passkey_sends_nothing_and_still_repaints(self):
        self.assertEqual(self.data["canceled"], [["prove", [["override", "t-1", "--mode", "flexible"]], "Start now t-1"], ["jobs"]])

    def test_the_pinned_home_tile_repaints_after_every_request_and_refusal(self):
        self.assertEqual(self.data["widget"], [["prove", [["override", "t-1", "--mode", "flexible"]], "Start now t-1"], ["jobs"], ["home"], ["send", "Start now t-1"], ["jobs"], ["home"], ["load"], ["jobs"], ["home"]])
        self.assertEqual(self.data["widgetGone"][1:], [["jobs"], ["home"]])
        self.assertEqual(self.data["widgetClosed"][1:], [["jobs"]])

    def test_negative_control_a_ghost_main_part_or_no_home_repaint_fails(self):
        self.assertIn(GREEN, self.source)
        self.assertIn(WIDGET, self.source)
        ghost = start_probe(self.source.replace(GREEN, 'const look = "ghost";'))
        self.assertNotIn("primary", ghost["look"]["main"])
        deaf = start_probe(self.source.replace(WIDGET, "if (false) {"))
        self.assertNotIn(["home"], deaf["widget"])
        self.assertNotEqual(deaf["widget"], self.data["widget"])


if __name__ == "__main__":
    unittest.main()
