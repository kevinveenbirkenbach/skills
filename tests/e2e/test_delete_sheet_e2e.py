from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

import hub_e2e_kit as base
from hub_case import HubCase
from test_hub_delete_sheet import write_sheet_tree

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-194-delete-sheet-shots")))
LONG = "feature/green-long-" + "-".join(["branch-name-that-keeps-going"] * 4)
ROWS = [
    (LONG, "green"),
    *((f"feature/green-{index:02d}", "green") for index in range(1, 12)),
    *((f"feature/yellow-{index:02d}", "yellow") for index in range(1, 5)),
    *((f"feature/unknown-{index:02d}", "unknown") for index in range(1, 3)),
    *((f"feature/red-{index:02d}", "red") for index in range(1, 3)),
]
DELETABLE = sorted(branch for branch, colour in ROWS if colour != "red")
OPEN = """(async () => {@HELPERS@
  const every = await until(() => document.querySelector('#page-tools button[aria-label="Delete all merged"]'), 8000);
  await until(() => document.querySelector("#main .branch-row"), 8000);
  if (!every) {
    return {error: "no Delete all merged"};
  }
  every.click();
  const box = await until(() => document.querySelector("#sheet:not([hidden]) tr.dry-run") && document.querySelector("#sheet .sheet-box"), 8000);
  if (!box) {
    return {error: "no dry run", sheet: text(document.getElementById("sheet")).slice(0, 300)};
  }
  const overlay = document.getElementById("sheet");
  await Promise.all(overlay.getAnimations({subtree: true}).filter((motion) => motion.effect && motion.effect.getComputedTiming().endTime !== Infinity).map((motion) => motion.finished.catch(() => null)));
  const table = box.querySelector("table.dry-runs");
  const sheet = box.getBoundingClientRect();
  const edge = table.getBoundingClientRect();
  const rows = all("tr.dry-run", box);
  const hint = (node) => node.getAttribute("data-tip") || node.getAttribute("title") || node.getAttribute("data-full-title") || "";
  const long = rows.map((row) => row.querySelector(".dry-branch")).find((cell) => text(cell).length > 80) || null;
  const confirm = () => all("button", box).find((node) => name(node) === "Delete");
  const found = {
    rows: rows.map((row) => [text(row.querySelector(".dry-branch code")), row.dataset.tone, all("button, input, select, a[href]", row).length]),
    summary: all(".dry-summary .pill", box).map(text),
    confirm: confirm() ? [text(confirm()), confirm().disabled] : null,
    inside: sheet.left >= -1 && sheet.right <= innerWidth + 1,
    wider: rows.filter((row) => row.getBoundingClientRect().left < edge.left - 1 || row.getBoundingClientRect().right > edge.right + 1).length,
    table: table.scrollWidth <= table.clientWidth + 1 && edge.right <= sheet.right + 1,
    overlay: overlay.scrollWidth <= overlay.clientWidth + 1,
    page: document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1,
    long: long ? [long.scrollWidth > long.clientWidth + 1, hint(long).split("\\n")[0]] : null,
  };@ACT@
  return found;
})()"""
ACT = """
  const signs = [];
  const real = window.fetch;
  window.fetch = (url, init) => {
    if (String(url) === "/api/sign") {
      signs.push(JSON.parse(init.body).items.map((item) => item.branch).sort());
    }
    return real(url, init);
  };
  for (const row of rows.filter((one) => one.dataset.tone === "bad")) {
    row.click();
    row.querySelector(".dry-branch code").click();
  }
  confirm().click();
  const outcome = await until(() => box.querySelector("[data-cleanup]") || all("p.muted", box).find((node) => text(node).startsWith("Not signed")), 20000);
  found.outcome = outcome ? outcome.dataset.cleanup || "unsigned" : null;
  found.signs = signs;"""


def probe(act: str) -> str:
    return OPEN.replace("@HELPERS@", base.HELPERS).replace("@ACT@", act)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestDeleteSheet(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        write_sheet_tree(self, ROWS)
        self.base = f"http://localhost:{self.port}/"

    def test_chromium_the_sheet_of_20_branches_fits_and_a_red_row_can_never_be_deleted(self):
        steps = [
            {"width": 1920, "height": 1080, "url": f"{self.base}?wide#artifacts/tree", "wait": 1500, "probe": probe(""), "shot": str(OUT / "chromium-1920-delete-sheet.png")},
            {"width": 1280, "height": 800, "url": f"{self.base}?narrow#artifacts/tree", "wait": 1500, "probe": probe(ACT), "shot": str(OUT / "chromium-1280-delete-sheet-signed.png")},
        ]
        data = self.drive(steps, self.authenticator())
        (OUT / "chromium-delete-sheet.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for width, found in zip((1920, 1280), data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                tones = [tone for _, tone, _ in found["rows"]]
                self.assertEqual(tones, ["bad"] * 2 + ["warn"] * 4 + ["ok"] * 14, found["rows"])
                self.assertEqual(sorted(branch for branch, tone, _ in found["rows"] if tone == "bad"), ["feature/red-01", "feature/red-02"])
                self.assertEqual([controls for _, _, controls in found["rows"]], [0] * 20)
                self.assertEqual([int(pill.split()[-1]) for pill in found["summary"]], [14, 4, 2])
                self.assertEqual((found["confirm"][0].split()[-1], found["confirm"][1]), ("18", False), found["confirm"])
                self.assertEqual((found["inside"], found["wider"], found["table"], found["overlay"], found["page"]), (True, 0, True, True, True), found)
                self.assertEqual(found["long"], [True, LONG])
        signed = data["results"][1]
        self.assertNotIn(signed["outcome"], (None, "unsigned"), signed)
        self.assertEqual(signed["signs"], [DELETABLE], "clicking a red row hands nothing to the passkey, and the one signed delete leaves it out")
        jobs = [json.loads(path.read_text(encoding="utf-8")) for path in sorted((self.cleanup / "jobs").glob("*.json"))]
        self.assertEqual([sorted(item["branch"] for item in job["items"]) for job in jobs], [DELETABLE])


if __name__ == "__main__":
    unittest.main()
