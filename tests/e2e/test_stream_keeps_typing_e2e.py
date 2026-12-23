from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import ASK, OPTIONS, iso

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-stream-keep-shots")))
COMMAND = "git commit -m 'stream keeps typing'"
QUESTION = "Merge the stream fix?"
TYPED = "rebase onto main first"
LINES = 300
DIFF = [{"path": "long.txt", "status": "M", "mode": "100644", "additions": LINES, "deletions": 0, "patch": f"@@ -0,0 +1,{LINES} @@\n" + "\n".join(f"+line {n}" for n in range(LINES)), "note": ""}]
PROBE = """(async () => {@HELPERS@
  const askOf = () => all("#main .feed > li.k-ask").find((li) => li.textContent.includes(@COMMAND@) && li.querySelector(".diff-scroll"));
  const choiceOf = () => all("#main .feed > li.k-decision").find((li) => li.textContent.includes(@QUESTION@) && li.querySelector(".option.other textarea"));
  const transcripts = async () => {
    Funnel.open(Funnel.VIEW_CAT);
    const chip = await until(() => all("#task-filter .stream-filters .chip").find((node) => text(node) === "Transcripts"), 4000);
    document.getElementById("task-filter").open = false;
    return chip;
  };
  const redrawn = async (find, row, chip) => {
    row.dataset.probe = "old";
    chip.click();
    return until(() => {
      const now = find();
      return now && now.dataset.probe !== "old" ? now : null;
    }, 15000);
  };
  await wholeEntry(await untilPaged(() => all("#main .feed > li.k-decision").find((li) => li.textContent.includes(@QUESTION@)), 10000));
  const choice = await untilPaged(choiceOf, 10000);
  if (!choice) {
    return {error: text(document.getElementById("main"))};
  }
  const chip = await transcripts();
  if (!chip) {
    return {error: "no Transcripts kind in the filter"};
  }
  const field = choice.querySelector(".option.other textarea");
  field.focus();
  field.value = @TYPED@;
  field.dispatchEvent(new Event("input", {bubbles: true}));
  field.setSelectionRange(6, 6);
  const typed = await redrawn(choiceOf, choice, chip);
  if (!typed) {
    return {error: "the stream never redrew the decision"};
  }
  const again = typed.querySelector(".option.other textarea");
  const kept = {focused: document.activeElement === again, value: again.value, caret: [again.selectionStart, again.selectionEnd]};
  await wholeEntry(await untilPaged(() => all("#main .feed > li.k-ask").find((li) => li.textContent.includes(@COMMAND@)), 10000));
  const ask = await untilPaged(askOf, 10000);
  if (!ask) {
    return {error: text(document.getElementById("main"))};
  }
  const scroller = ask.querySelector(".diff-scroll");
  scroller.scrollTop = 200;
  const top = scroller.scrollTop;
  const scrolled = await redrawn(askOf, ask, await transcripts());
  if (!scrolled) {
    return {error: "the stream never redrew the ask", top};
  }
  return {top, after: scrolled.querySelector(".diff-scroll").scrollTop, ...kept};
})()"""


class TestStreamKeepsTyping(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        now = time.time()
        self.write_council({"work/s1/claim.json": {"office": "work/s1", "session": "s1", "runtime": "claude", "name": "Skills session", "since": iso(now - 86400), "beat": now, "work": "stream"}})
        status, _, body = self.post_json("/api/asks", {**ASK, "command": COMMAND, "session": "s1", "diff": DIFF}, self.local())
        self.assertEqual(status, 201, body)
        decided = self.tool("decision_request", {"question": QUESTION, "options": OPTIONS, "agent": "Skills session", "recommended": ""})
        self.assertFalse(decided["isError"], decided)
        OUT.mkdir(parents=True, exist_ok=True)

    def check(self, browser: str, driver: str, binary: str) -> None:
        script = PROBE.replace("@HELPERS@", base.HELPERS).replace("@COMMAND@", json.dumps(COMMAND)).replace("@QUESTION@", json.dumps(QUESTION)).replace("@TYPED@", json.dumps(TYPED))
        steps = [{"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?1366#stream", "wait": 1500, "probe": script, "shot": str(OUT / f"{browser}-1366-stream.png")}]
        data = self.drive(steps, None, driver, binary)
        (OUT / f"{browser}-stream.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertGreater(found["top"], 0, found)
        self.assertEqual((found["after"], found["focused"], found["value"], found["caret"]), (found["top"], True, TYPED, [6, 6]), found)

    @unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
    def test_chromium_keeps_the_typed_answer_its_focus_and_the_diff_scroll_across_a_stream_redraw(self):
        self.check("chromium", "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))

    def test_firefox_keeps_the_typed_answer_its_focus_and_the_diff_scroll_across_a_stream_redraw(self):
        self.check("firefox", "bidi.mjs", os.environ.get("FIREFOX", "firefox"))


if __name__ == "__main__":
    unittest.main()
