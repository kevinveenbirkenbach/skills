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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "human-agents-shots")))
PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
SAMPLE = {
    "version": 1, "t": 1, "checked": 1, "viewer": "operator-login", "owners": ["infinito-nexus"], "error": "", "skipped": "", "rate": {}, "issues": [],
    "prs": [{"kind": "pr", "repo": "infinito-nexus/core", "number": 301, "url": "https://github.com/infinito-nexus/core/pull/301", "title": "Pin the image", "author": "alice", "labels": [],
             "created": "2026-11-20T08:00:00Z", "updated": "2026-11-29T09:00:00Z", "pushed": "2026-11-28T10:00:00Z", "draft": False, "review_decision": "REVIEW_REQUIRED", "checks": "SUCCESS",
             "base": "main", "head": "update/pin", "sha": "1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d", "files": 1, "infinito": True, "sources": ["waits"], "waits": ["review_requested"], "paths": []}],
}
TOGGLE = """
  const shown = async (mode) => {
    document.querySelector(`.scope-switch [data-scope-filter="${mode}"]`).click();
    await sleep(400);
    const ids = all("#main [data-pick]").map((node) => node.dataset.pick);
    return {people: ids.filter((id) => id.startsWith("person:")).length, others: ids.filter((id) => !id.startsWith("person:") && id !== "Operator").length};
  };
  const modes = {external: await shown("external"), internal: await shown("internal"), all: await shown("all")};
  const result = {modes, avatar: Boolean(document.querySelector('#main [data-face^="person:"] image.human-avatar')), wide: document.documentElement.scrollWidth > innerWidth + 1};
"""
CONFIRM = """(async () => {@HELPERS@
  if (!(await screenShown(8000)) || !(await until(() => document.querySelector(".scope-switch"), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  document.querySelector('.scope-switch [data-scope-filter="principals"]').click();
  const row = await until(() => document.querySelector('.person-suggestion[data-github="alice"]'), 8000);
  if (!row) {
    return {error: "no suggestion for alice"};
  }
  all("button", row).find((button) => name(button) === "Confirm …").click();
  const form = await until(() => row.querySelector(".person-form"), 3000);
  form.elements.matrix.value = "@alice:hs.test";
  form.querySelector('button[type="submit"]').click();
  const confirmed = Boolean(await until(() => document.querySelector('#main [data-face^="person:"]'), 15000));
  document.querySelector("#popup") && document.querySelector("#popup").close();
@TOGGLE@
  return {confirmed, ...result};
})()"""
LOOK = """(async () => {@HELPERS@
  if (!(await screenShown(8000)) || !(await until(() => document.querySelector(".scope-switch"), 8000))) {
    return {error: text(document.getElementById("main"))};
  }
@TOGGLE@
  return result;
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestHumanAgents(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        (self.kept / "github").mkdir()
        (self.kept / "github" / "github.json").write_text(json.dumps(SAMPLE), encoding="utf-8")
        (self.kept / "people").mkdir()
        (self.kept / "people" / "github-alice").write_bytes(PNG)

    def steps(self) -> list[dict]:
        local = f"http://localhost:{self.port}/"
        probe = (lambda text: text.replace("@HELPERS@", base.HELPERS).replace("@TOGGLE@", TOGGLE))
        return [
            {"width": 1920, "height": 1080, "url": f"{local}?1920#agents/orbit", "wait": 1500, "probe": probe(CONFIRM), "shot": str(OUT / "chromium-1920-people.png")},
            {"width": 390, "height": 844, "url": f"{local}?390#agents/orbit", "wait": 1500, "probe": probe(LOOK), "shot": str(OUT / "chromium-390-people.png")},
        ]

    def test_chromium_confirms_a_github_author_as_external_and_toggles_all_internal_external_at_1920_and_390(self):
        data = self.drive(self.steps(), self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        (OUT / "chromium-people.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        confirmed, narrow = data["results"]
        self.assertTrue(confirmed.get("confirmed"), confirmed)
        for width, row in ((1920, confirmed), (390, narrow)):
            with self.subTest(width=width):
                self.assertNotIn("error", row, row)
                self.assertEqual(row["modes"]["external"]["people"], 1)
                self.assertEqual(row["modes"]["internal"]["people"], 0)
                self.assertGreater(row["modes"]["internal"]["others"], 0)
                self.assertEqual(row["modes"]["all"]["people"], 1)
                self.assertTrue(row["avatar"], row)
                self.assertFalse(row["wide"], row)


if __name__ == "__main__":
    unittest.main()
