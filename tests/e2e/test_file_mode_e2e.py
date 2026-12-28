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

import test_match_release_card_e2e as released

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-116-shots")))
PY = 'def run():\n    return "done"  # note'
MD = "# Title\n\n<script>alert(1)</script>\n\n```mermaid\ngraph TD\n  A-->B\n```"
HTML = '<!doctype html><title>framed</title><style>p { color: rgb(255, 0, 0); }</style><script>parent.postMessage("ran", "*");</script><p>hi</p><img src="https://example.org/x.png">'
FILES = """(async () => {@HELPERS@@CARD@@STEPS@
  const requests = (part) => performance.getEntriesByType("resource").map((entry) => entry.name).filter((name) => name.includes(part)).length;
  const ran = [];
  window.addEventListener("message", (event) => ran.push(event.data));
  const framed = [];
  document.addEventListener("load", (event) => event.target.tagName === "IFRAME" && framed.push(event.target), true);
  await screenShown(8000);
  if (!(await until(card, 8000)) || (card().dataset.card !== "@COMMIT@" && !(await pick("@COMMIT@")))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await rest();
  const file = (path) => card().querySelector(`.match-file[data-path="${path}"]`);
  const press = async (path, label) => {
    const target = file(path);
    target.open = true;
    target.querySelector(`.file-modes button[aria-label="${label}"]`).click();
    await rest();
  };
  const found = {before: [requests("/api/files/"), requests("/vendor/mermaid")], pressed: all(".file-modes", card()).map((bar) => bar.querySelector('[aria-pressed="true"]').getAttribute("aria-label"))};
  await press("src/app.py", "File");
  found.py = {tokens: all(".file-code .tok-k, .file-code .tok-s, .file-code .tok-c", file("src/app.py")).length, styled: all("[style]", file("src/app.py")).length, mermaid: requests("/vendor/mermaid")};
  await press("src/app.py", "Old");
  found.old = text(file("src/app.py").querySelector(".file-code"));
  await press("docs/read.md", "File");
  await until(() => { const block = file("docs/read.md").querySelector(".md-mermaid"); return block && block.dataset.state !== "source"; }, 10000);
  found.md ={heading: text(file("docs/read.md").querySelector(".md-view h1")), raw: all(".md-view script", file("docs/read.md")).length, text: text(file("docs/read.md").querySelector(".md-view")),
    mermaid: (file("docs/read.md").querySelector(".md-mermaid") || {dataset: {}}).dataset.state, svg: all(".md-mermaid svg", file("docs/read.md")).length, loads: requests("/vendor/mermaid")};
  await press("site/page.html", "File");
  const frame = file("site/page.html").querySelector("iframe");
  await need("the load of the framed page", () => framed.length);
  await rest();
  found.html = {sandbox: frame && frame.getAttribute("sandbox"), src: frame && frame.getAttribute("src"), ran: ran.slice(), outside: requests("example.org")};
  found.files = requests("/api/files/");
  found.wide = document.documentElement.scrollWidth > innerWidth + 1;
  return found;
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestFileMode(released.ReleaseDeck):
    def setUp(self):
        super().setUp()
        diff = [
            {"path": "docs/read.md", "status": "A", "mode": "100644", "additions": 1, "deletions": 0, "patch": "@@ -0,0 +1 @@\n+# Title", "note": ""},
            {"path": "site/page.html", "status": "A", "mode": "100644", "additions": 1, "deletions": 0, "patch": "@@ -0,0 +1 @@\n+<p>hi</p>", "note": ""},
            {"path": "src/app.py", "status": "M", "mode": "100644", "additions": 1, "deletions": 1, "patch": '@@ -1,2 +1,2 @@\n def run():\n-    return 1\n+    return "done"  # note', "note": ""},
        ]
        files = {"docs/read.md": {"old": None, "new": MD}, "site/page.html": {"old": None, "new": HTML}, "src/app.py": {"old": "def run():\n    return 1", "new": PY}}
        arguments = {**self.arguments("feat: file mode", "", self.page("feature-files.html", "<!doctype html><title>p</title>")), "worktree": "/repo/.worktrees/feature/files", "branch": "feature/files", "agent": "Stage", "diff": diff, "files": files}
        result = self.tool("review_request", arguments)
        self.assertFalse(result["isError"], result)
        self.commit = result["structuredContent"]["id"]

    def test_chromium_file_mode_highlights_renders_and_frames_lazily_without_running_a_script(self):
        sizes = ((390, 844), (1366, 768), (1920, 1080))
        steps = [{"width": width, "height": height, "url": f"{self.base}?{width}-files#tasks/match", "shot": str(OUT / f"chromium-{width}-files.png"),
                  "probe": released.probe(FILES, commit=f"review:{self.commit}")} for width, height in sizes]
        OUT.mkdir(parents=True, exist_ok=True)
        data = self.drive(steps, None, init=released.INIT)
        (OUT / "chromium-files.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error and "mermaid" not in error], [])
        for (width, _), found in zip(sizes, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual(found["before"], [0, 0], found)
                self.assertEqual(found["pressed"], ["Diff", "Diff", "Diff"], found)
                self.assertGreaterEqual(found["py"]["tokens"], 3, found)
                self.assertEqual((found["py"]["styled"], found["py"]["mermaid"]), (0, 0), found)
                self.assertIn("return 1", found["old"], found)
                self.assertEqual((found["md"]["heading"], found["md"]["raw"]), ("Title", 0), found)
                self.assertIn("<script>alert(1)</script>", found["md"]["text"], found)
                self.assertEqual(found["md"]["loads"], 1, found)
                self.assertEqual((found["md"]["mermaid"], found["md"]["svg"]), ("drawn", 1), found)
                self.assertEqual(found["html"]["sandbox"], "", found)
                self.assertIn("/frame?path=site%2Fpage.html&side=new", found["html"]["src"], found)
                self.assertEqual((found["html"]["ran"], found["html"]["outside"]), ([], 0), found)
                self.assertFalse(found["wide"], found)


if __name__ == "__main__":
    unittest.main()
