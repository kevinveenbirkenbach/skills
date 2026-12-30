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
from review_support import fixture, git, install, review

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-479-review-models-shots")))
WIDTHS = ((1920, 1080), (390, 844))
PARTS = ["review-reader", "review-standards", "review-legal", "review-skeptic", "review-blocker"]
SETTINGS = """(async () => {@HELPERS@
  const section = await untilPaged(() => document.querySelector("#main form.hub-rules .review-models"), 8000);
  if (!section) {
    return {error: "no review section in the hub rules"};
  }
  section.scrollIntoView();
  const box = section.getBoundingClientRect();
  return {fields: [...section.querySelectorAll("input, select, textarea")].map((field) => field.getAttribute("aria-label")), inside: box.left >= 0 && box.right <= innerWidth + 1};
})()""".replace("@HELPERS@", base.HELPERS)
ROUTING = """(async () => {@HELPERS@
  if (!(await controlsTab("rules/routing"))) return {error: "no routing leaf"};
  const form = () => document.querySelector("#main form.routing-form");
  if (!(await until(form, 8000))) return {error: "no routing form"};
  const rows = [...form().querySelectorAll('.routing-matrix tr[data-class^="review-"]')].filter((row) => !row.querySelector('[name^="small-"]') && row.dataset.class !== "review-lens");
  const parts = rows.map((row) => row.dataset.class);
  const efforts = rows.map((row) => Boolean(row.querySelector('select[name^="effort-"]')));
  const said = rows.map((row) => row.textContent.includes("by occasion"));
  form().querySelector('select[name="tier-review-standards"]').value = "fast";
  form().requestSubmit();
  const stored = async () => (await (await fetch("/api/routing", {credentials: "same-origin"})).json()).setting.general.classes;
  await until(async () => (await stored())["review-standards"], 15000);
  return {parts, efforts, said, classes: await stored()};
})()""".replace("@HELPERS@", base.HELPERS)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestReviewModels(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tree = Path(tmp.name)
        self.env = {**install(self.tree, False), "AGENTS_COUNCIL_ROOT": str(self.council)}
        self.repo = fixture(self.tree)
        self.target = f"range {git(self.repo, 'rev-parse', '@{u}').strip()}..HEAD"

    def standards(self) -> str:
        """Returns:
            The model the plan of a FULL review names for its standards lens.
        """
        done = review(self.tree, self.env, "plan", "--repo", str(self.repo), "--target", self.target, "--tier", "full")
        self.assertEqual(done.returncode, 0, done.stderr)
        return next(item["model"] for item in json.loads(done.stdout)["lenses"] if item["lens"] == "standards")

    def test_the_settings_page_holds_the_line_limit_and_no_second_table_of_models_at_1920_and_390(self):
        for width, height in WIDTHS:
            with self.subTest(width=width):
                step = {"width": width, "height": height, "url": f"http://localhost:{self.port}/?{width}#rules/rules/dialogs", "probe": SETTINGS, "shot": str(OUT / f"chromium-{width}-review.png")}
                data = self.drive([step], self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
                self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
                self.assertEqual(data["results"][0], {"fields": ["MEDIUM above this many changed lines"], "inside": True})

    def test_the_routing_table_shows_each_part_of_a_review_and_an_edit_there_reaches_the_next_plan(self):
        self.assertEqual(self.standards(), "opus")
        step = {"width": 1366, "height": 900, "url": f"http://localhost:{self.port}/?routing#rules", "probe": ROUTING, "shot": str(OUT / "chromium-review-routing.png")}
        data = self.drive([step], self.authenticator())
        self.assertEqual(data["errors"], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual((found["parts"], found["efforts"], found["said"]), (PARTS, [False] * len(PARTS), [True] * len(PARTS)))
        self.assertEqual(found["classes"], {"review-standards": {"tier": "fast"}})
        self.assertEqual(self.standards(), "haiku")


if __name__ == "__main__":
    unittest.main()
