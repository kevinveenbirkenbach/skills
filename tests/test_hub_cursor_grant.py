from __future__ import annotations

import json
import subprocess
import unittest

from test_hub_grant_mode import MODULES, PROBE, TEMPLATES

CURSOR = r"""
(async () => {
  const proofs = [];
  const toasts = [];
  toast = (title) => { toasts.push(title); return {remove() {}}; };
  undoToast = () => {};
  proofFor = async (entries, label, gone, items) => { proofs.push(items); return {proof: "p"}; };
  sendJson = async () => ({ok: true, data: {id: "b1", due: 0}});
  const settle = async () => { for (let round = 0; round < 50; round += 1) { await null; } };
  mode.value = "direct";
  cursorMark = {key: "", sig: ""};
  const shown = {...items.run};
  const swapped = {...items.run, title: "make wipe", command: "make wipe"};
  state.inbox = [shown];
  inboxDrawn = [shown];
  moveCursor(0);
  state.inbox = [swapped];
  inboxDrawn = [swapped];
  SHORTCUT_RUNS["inbox-grant"]();
  await settle();
  const out = {swapped: {proofs: proofs.length, toasts: toasts.length}};
  moveCursor(0);
  SHORTCUT_RUNS["inbox-grant"]();
  await settle();
  out.moved = {proofs: proofs.length, signed: JSON.stringify(proofs)};
  console.log(JSON.stringify(out));
})().catch((error) => { console.error(error && error.stack || error); process.exit(1); });
"""


class TestKeyboardGrantsTheRowUnderTheCursor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        probe = PROBE.replace("const probe = `", f"const probe = {json.dumps(CURSOR)};\nconst unused = `", 1)
        done = subprocess.run(["node", "-e", probe, str(TEMPLATES), json.dumps([*MODULES, "page-console.js", "page-keyboard.js"])], capture_output=True, text=True, timeout=60, check=False)
        if done.returncode != 0:
            raise AssertionError(done.stderr[-4000:])
        cls.data = json.loads(done.stdout.splitlines()[0])

    def test_a_row_swapped_under_the_cursor_since_its_last_move_is_never_granted(self):
        self.assertEqual(self.data["swapped"], {"proofs": 0, "toasts": 1})

    def test_after_the_cursor_moves_onto_it_again_the_row_it_shows_is_granted(self):
        self.assertEqual(self.data["moved"]["proofs"], 1)
        self.assertIn("make wipe", self.data["moved"]["signed"])


if __name__ == "__main__":
    unittest.main()
