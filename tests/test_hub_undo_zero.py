from __future__ import annotations

import json
import re
import subprocess
import unittest

from hub_support import HUB

INBOX = HUB / "templates" / "page-inbox.js"
NOW = 1_000
PROBE = r"""
const vm = require("vm");
const [source, now] = [process.argv[1], Number(process.argv[2])];
const run = (due) => {
  const calls = {toasts: [], clocks: [], loads: 0};
  const sandbox = {
    nowSeconds: () => now,
    toast: (title, lines, ok) => calls.toasts.push([title, lines, ok]),
    load: () => { calls.loads += 1; },
    undoClock: (id, label, until) => calls.clocks.push([id, label, until]),
    send: async () => ({ok: true}),
  };
  vm.runInNewContext(`${source}\nundoToast({id: "b1", due: ${JSON.stringify(due)}}, "Granted 2");`, sandbox);
  return calls;
};
console.log(JSON.stringify({zero: run(now), past: run(now - 5), none: run(null), ten: run(now + 10)}));
"""


def undo_toast(source: str) -> str:
    """Args:
        source: page-inbox.js.

    Returns:
        The text of its function undoToast, up to its closing brace.
    """
    found = re.search(r"^  function undoToast\(.*?^  \}$", source, re.DOTALL | re.MULTILINE)
    if not found:
        raise AssertionError("page-inbox.js lost undoToast")
    return found.group(0)


def probed(swap: tuple[str, str] | None = None) -> dict:
    """Args:
        swap: (old, new) replaced once in undoToast for a negative control.

    Returns:
        The toasts, undo clocks and reloads undoToast starts for a batch due now, in the past, without a due time and
        10 s ahead.
    """
    code = undo_toast(INBOX.read_text(encoding="utf-8"))
    if swap:
        if swap[0] not in code:
            raise AssertionError(f"undoToast lost {swap[0]!r}")
        code = code.replace(*swap, 1)
    done = subprocess.run(["node", "-e", PROBE, code, str(NOW)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


class TestUndoAtZero(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = probed()

    def test_a_batch_due_now_or_earlier_applies_at_once_without_an_undo_toast(self):
        for name in ("zero", "past", "none"):
            with self.subTest(batch=name):
                calls = self.data[name]
                self.assertEqual(calls["clocks"], [], calls)
                self.assertEqual(calls["toasts"], [["Granted 2", ["Done: no undo window is set."], True]], calls)
                self.assertEqual(calls["loads"], 1, calls)

    def test_a_batch_due_ahead_gets_its_undo_toast(self):
        self.assertEqual(self.data["ten"], {"toasts": [], "clocks": [["b1", "Granted 2", NOW + 10]], "loads": 0})

    def test_negative_control_a_toast_for_every_batch_shows_an_undo_at_zero(self):
        loose = probed(("if (!(batch.due > nowSeconds())) {", "if (false) {"))
        self.assertEqual(loose["zero"]["clocks"], [["b1", "Granted 2", NOW]])


if __name__ == "__main__":
    unittest.main()
