"""Requirement 293 decision 4 read off the hub's own request log: opening Home issues no request that a Controls leaf
makes of its own once it opens, and Home holds no Controls leaf node. Each window of the log opens and closes with a
request of the test's own, sent once no request of the page is in flight. The page's polls stay off: every interval and
the Match read that every page arms by timeout, so a poll never counts as a request of the window it lands in."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

import hub_e2e_kit as base
from hub_support import server
from test_leaf_pages_e2e import IDLE, IDLE_MS, QUIET_FRAMES, TRACK

OUT = Path(os.environ.get("E2E_OUT") or Path(tempfile.gettempdir()) / "hub-293-requests")
OPENS = "/e2e-open/"
CLOSES = "/e2e-close/"
PLANT = "/e2e-planted"
HOME = "home"
CONTROL = "control"
LEAF = "leaf-"
INIT = "() => {\n  window.setInterval = () => 0;\n  const arm = window.setTimeout;\n  window.setTimeout = (task, ...rest) => (task && task.name === \"fetchMatch\" ? 0 : arm(task, ...rest));\n  (" + TRACK + ")();\n}"
OPEN = """(async () => {@HELPERS@@IDLE@
  const edge = (prefix, name) => fetch(`${prefix}${name}`, {cache: "no-store"}).catch(() => null);
  const settled = [await idle()];
  const built = all("#main .controls-leaf").length;
  await edge("@CLOSES@", "@HOME@");
  const visit = async (name, hash, plant) => {
    await edge("@OPENS@", name);
    location.hash = hash;
    if (plant) {
      fetch("@PLANT@", {cache: "no-store"}).catch(() => null);
    }
    settled.push(await idle());
    await edge("@CLOSES@", name);
  };
  const other = Nav.TABS.map(([id]) => id).find((id) => id !== Nav.route(location.hash, 0).screen && !Nav.subViews(id).length);
  await visit("@CONTROL@", Nav.hashOf(other, null), false);
  const leaves = Nav.leaves("rules");
  for (const leaf of leaves) {
    await visit(`@LEAF@${leaf}`, Nav.hashOf("rules", leaf), leaf === leaves[0]);
  }
  return {built, other, leaves, settled};
})()"""


def windows(paths: list[str]) -> tuple[dict[str, set[str]], set[str]]:
    """Args:
        paths: the request paths of the hub log in the order it wrote them, from the page load on.

    Returns:
        (found, stray): per window the paths the page requested between its opening and its closing request, the load
        counting as open until its first closing request, and the paths requested outside every window.
    """
    found: dict[str, set[str]] = {}
    current: set[str] | None = set()
    stray: set[str] = set()
    for path in paths:
        if path.startswith(OPENS):
            current = set()
        elif path.startswith(CLOSES):
            found[path.removeprefix(CLOSES)] = current if current is not None else set()
            current = None
        elif current is not None:
            current.add(path)
        else:
            stray.add(path)
    return found, stray


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestLeafRequests(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)

    def logged(self) -> list[str]:
        """Returns:
            The path of every request the hub answered so far, in its log's order.
        """
        return [str(call.args[2]) for call in server.Handler.log_message.call_args_list if len(call.args) == 5]

    def test_opening_home_requests_nothing_a_controls_leaf_requests_once_it_opens(self):
        source = OPEN.replace("@HELPERS@", base.HELPERS).replace("@IDLE@", IDLE)
        marks = {"OPENS": OPENS, "CLOSES": CLOSES, "PLANT": PLANT, "HOME": HOME, "CONTROL": CONTROL, "LEAF": LEAF, "IDLE_MS": str(IDLE_MS), "QUIET": str(QUIET_FRAMES)}
        for mark, value in marks.items():
            source = source.replace(f"@{mark}@", value)
        before = len(self.logged())
        data = self.drive([{"width": 1366, "height": 768, "url": f"{self.base}?requests#{HOME}", "wait": 1500, "probe": source, "shot": str(OUT / "chromium-requests.png")}], None, init=INIT)
        found, stray = windows(self.logged()[before:])
        (OUT / "chromium-requests.json").write_text(json.dumps({**data, "windows": {mark: sorted(paths) for mark, paths in found.items()}, "stray": sorted(stray)}, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        result = data["results"][0]
        self.assertNotIn("error", result, result)
        self.assertNotIn(False, result["settled"], result)
        self.assertEqual(result["built"], 0, result)
        leaves = [f"{LEAF}{leaf}" for leaf in result["leaves"]]
        self.assertEqual(sorted(mark for mark in found if mark.startswith(LEAF)), sorted(leaves), found)
        self.assertEqual([mark for mark, paths in found.items() if PLANT in paths], [leaves[0]], found)
        own = set().union(*(found[mark] for mark in leaves)) - found[CONTROL] - {PLANT}
        self.assertTrue(own, found)
        self.assertEqual(sorted(found[HOME] & own), [], found)


if __name__ == "__main__":
    unittest.main()
