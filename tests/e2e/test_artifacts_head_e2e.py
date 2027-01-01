from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-045-shots")))
WIDTHS = ((1920, 1080), (1366, 768), (390, 844))
HEAD = """(async () => {@HELPERS@
  const head = await until(() => {
    const found = document.querySelector("#page-tools .art-head");
    return found && found.querySelector(".art-count").textContent && found.querySelector(".delete-blocked") ? found : null;
  }, 10000);
  if (!head) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await rest();
  const items = (node) => (getComputedStyle(node).display === "contents" ? [...node.children].flatMap(items) : [node]);
  const shown = [...head.children].flatMap(items).filter((child) => child.getClientRects().length);
  const boxes = shown.map((child) => child.getBoundingClientRect()).sort((a, b) => a.top - b.top);
  let [lines, bottom] = [0, -Infinity];
  for (const box of boxes) {
    if (box.top >= bottom - 1) {
      lines += 1;
      bottom = box.bottom;
    } else {
      bottom = Math.max(bottom, box.bottom);
    }
  }
  const look = getComputedStyle(head);
  const inner = head.clientHeight - parseFloat(look.paddingTop) - parseFloat(look.paddingBottom);
  const row = Math.max(...shown.map((child) => child.getBoundingClientRect().height));
  const count = head.querySelector(".art-count");
  const chip = head.querySelector(".delete-blocked");
  const every = head.querySelector('button[aria-label="Delete all merged"]');
  const controls = all(":is(.btn, input, select, .segmented, .art-chip, .mic-line):not(.mic-line *, .menu-box *, .segmented > *)", head).filter((node) => node.getClientRects().length);
  const inside = (node) => {
    const own = node.getBoundingClientRect(), group = node.parentElement.getBoundingClientRect();
    return own.top >= group.top && own.bottom <= group.bottom;
  };
  const protruding = all(".segmented > button", head).filter((node) => node.getClientRects().length && !inside(node)).map((node) => node.getAttribute("aria-label") || text(node));
  const overflow = head.scrollWidth > head.clientWidth + 1;
  head.querySelector(".art-summary").open = true;
  await rest();
  return {
    zones: [...head.children].map((node) => node.className), heights: [...new Set(controls.map((node) => Math.round(node.getBoundingClientRect().height)))],
    tally: all(".art-tally dt", head).map(text), more: all(".art-more .task-menu-section h3", head).map(text),
    lines, protruding, inner: Math.round(inner), row: Math.round(row), overflow,
    count: {text: text(count), title: count.title, ellipsis: getComputedStyle(count).textOverflow, nowrap: getComputedStyle(count).whiteSpace},
    chip: {title: chip.title, beside: chip.parentElement === every.closest(".why-off").parentElement},
    every: {disabled: every.disabled, wrapper: every.closest(".why-off").title},
    wide: document.documentElement.scrollWidth > innerWidth + 1,
  };
})()"""


HINT = """(async () => {@HELPERS@
  const hint = await until(() => document.querySelector("#page-tools .art-head .space-hint"), 15000);
  if (!hint) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await rest();
  const said = (node) => [node.innerText, ...all("*", node).map((one) => getComputedStyle(one, "::after").content + getComputedStyle(one, "::before").content)].join(" ");
  const tip = hint.title || hint.dataset.tip || "";
  const words = tip.split("·").map((part) => part.trim()).filter(Boolean);
  const bar = said(document.getElementById("page-tools"));
  return {icons: all("#page-tools .space-hint").length, seen: hint.getClientRects().length > 0, words, shown: words.filter((word) => bar.toLowerCase().includes(word.toLowerCase()))};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestArtifactsHead(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.write_fixture("branch-tree-tokenless.json")
        data = json.loads(self.tree_file.read_text(encoding="utf-8"))
        data["repos"] = [repo for repo in data["repos"] if repo["forge"] != "none"]
        self.tree_file.write_text(json.dumps(data), encoding="utf-8")

    def test_chromium_keeps_the_artifacts_head_on_one_line_from_1024_px_and_moves_delete_blocked_into_a_chip(self):
        steps = [{"width": width, "height": height, "url": f"http://localhost:{self.port}/?{width}#artifacts/tree", "probe": HEAD.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / f"chromium-{width}-artifacts-head.png")} for width, height in WIDTHS]
        data = self.drive(steps, None)
        (OUT / "chromium-artifacts-head.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        reason = "no GitHub token in the Secret Service"
        for (width, _), found in zip(WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertFalse(found["wide"], found)
                self.assertEqual(found["lines"], 1, found)
                if width >= 1024:
                    self.assertFalse(found["overflow"], found)
                    self.assertLessEqual(abs(found["inner"] - found["row"]), 2, found)
                self.assertEqual(found["zones"], ["art-zone art-left", "art-zone art-middle", "art-zone art-right"], found)
                self.assertEqual((found["heights"], found["protruding"]), ([32], []), found)
                self.assertEqual(found["tally"], ["Deletable now", "Waiting for the GitHub token", "Held by a worktree: use branch gc", "Kept by the --local dry run"], found)
                self.assertEqual(found["more"], ["Refresh", "Delete and keys"], found)
                self.assertRegex(found["count"]["text"], r"^\d+ repos · \d\d:\d\d$")
                self.assertRegex(found["count"]["title"], r"^\d+ repositories, read at \d\d:\d\d; open for the counts$")
                self.assertEqual((found["count"]["ellipsis"], found["count"]["nowrap"]), ("ellipsis", "nowrap"), found)
                self.assertEqual(found["chip"], {"title": f"Delete blocked: {reason}", "beside": True}, found)
                self.assertEqual(found["every"], {"disabled": True, "wrapper": f"Delete all merged blocked: {reason}"}, found)

    def test_chromium_shows_one_info_icon_and_no_part_of_the_hint_as_text_in_the_whole_bar_of_the_3d_view(self):
        step = {"width": 1280, "height": 800, "url": f"http://localhost:{self.port}/?hint#artifacts/3d", "probe": HINT.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-1280-artifacts-hint.png")}
        data = self.drive([step], None)
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertGreater(len(found["words"]), 1, found)
        self.assertEqual((found["icons"], found["seen"], found["shown"]), (1, True, []), found)


if __name__ == "__main__":
    unittest.main()
