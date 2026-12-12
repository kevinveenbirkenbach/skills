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

import test_match_release_card_e2e as deck

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-321-files-only-shots")))
WALKED = """(async () => {@HELPERS@@CARD@@STEPS@
  await screenShown(8000);
  if (!(await until(() => card() && card().dataset.card === "@COMMIT@", 8000)) && !(await pick("@COMMIT@"))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await sleep(500);
  const accept = () => document.querySelector("#main .match-stack > .match-actions .match-accept");
  const before = {disabled: accept().disabled, patches: all(".match-file[data-mode='files']", card()).length};
  deckKey("e");
  await until(() => filePage() !== null && card(), 3000);
  const drawn = all(".match-focus-stream > .match-file", card()).map((file) => [file.dataset.mode || "", all("tr[data-line]", file).length > 0]);
  deckKey("e");
  await until(() => filePage() === null && card(), 3000);
  const pages = await seeFiles();
  await sleep(300);
  return {before, drawn, pages, marks: all(".file-seen", card()).map((mark) => mark.dataset.seen), after: accept().disabled};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchFilesOnly(deck.ReleaseDeck):
    def test_chromium_files_only_draws_every_file_open_in_the_detail_view_and_walking_it_opens_accept(self):
        OUT.mkdir(parents=True, exist_ok=True)
        settings = self.snapshot()["settings"]
        payload = {**settings, "diffs": {**settings["diffs"], "commit": "files"}, "proof": None}
        self.assertEqual(self.post_json("/api/settings", payload, self.guard(self.host))[0], 200)
        step = {"width": 1366, "height": 900, "url": f"{self.base}?files-only#tasks/match", "wait": 1500, "shot": str(OUT / "chromium-1366-files-only.png"),
                "probe": deck.probe(WALKED, commit=f"review:{self.commit}")}
        data = self.drive([step], None, init=deck.INIT)
        (OUT / "chromium-files-only.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        files = len(found["drawn"])
        self.assertEqual(found["before"], {"disabled": True, "patches": files}, found)
        self.assertEqual(found["drawn"], [["", True]] * files, found)
        self.assertEqual(found["pages"], list(range(files)), found)
        self.assertEqual((found["marks"], found["after"]), (["seen"] * files, False), found)


if __name__ == "__main__":
    unittest.main()
