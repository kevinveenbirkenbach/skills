from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import iso
from kvb_orchestrator import batches

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-answer-grow-shots")))
WIDTHS = ((390, 844), (1366, 768))
SENT_AT = 1366
QUESTION = "Which branch keeps the fix?"
LONG = " ".join(["answer"] * 43)
TWENTY = "\n".join(f"line {index}" for index in range(20))
SENT = f"{LONG}\n{TWENTY}"
LOAD = """(async () => {@HELPERS@
  window.posted = [];
  const send = window.fetch.bind(window);
  window.fetch = async (path, init) => {
    if (String(path) === "/api/inbox/approve") {
      window.posted.push(JSON.parse(init.body).items.map((item) => [item.kind, item.verb, item.label]));
    }
    return send(path, init);
  };
  const row = await until(() => all("#main .inbox-list > li").find((li) => li.textContent.includes(@QUESTION@)), 8000);
  if (!row) {
    return {error: text(document.getElementById("main"))};
  }
  const area = await until(() => row.querySelector(".option.other .mic-line > textarea[data-grow]"), 4000);
  if (!area) {
    return {error: "no growing Other field"};
  }
  const frame = area.closest(".mic-frame");
  const height = (node) => Math.round(node.getBoundingClientRect().height * 10) / 10;
  const grown = {field: height(area), frame: height(frame), rows: area.rows};
  const line = Object.assign(document.createElement("input"), {className: "field", type: "text"});
  area.before(line);
  area.hidden = true;
  await sleep(50);
  const today = {field: height(line), frame: height(frame)};
  line.remove();
  area.hidden = false;
  area.focus();
  return {grown, today};
})()"""
LOOK = """(async () => {@HELPERS@
  await sleep(150);
  const area = document.activeElement;
  if (!area || area.tagName !== "TEXTAREA" || !("grow" in area.dataset)) {
    return {error: "the Other field lost the focus", tag: area ? area.tagName : null};
  }
  return {value: area.value, rows: area.rows, sideways: area.scrollWidth > area.clientWidth + 1, full: area.scrollHeight <= area.clientHeight + 1, sent: window.posted.length, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
SEND = """(async () => {@HELPERS@
  const area = document.activeElement;
  const shown = new Set(all("#toasts .toast"));
  area.dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", ctrlKey: true, bubbles: true, cancelable: true}));
  const toast = await until(() => all("#toasts .toast").filter((box) => !shown.has(box)).map(text).find((entry) => entry.startsWith("Choice:")), 20000);
  return {toast, posted: window.posted};
})()"""


def probe(script: str) -> str:
    """Args:
        script: LOAD, LOOK or SEND.

    Returns:
        The script with the page helpers and the question filled in.
    """
    return script.replace("@HELPERS@", base.HELPERS).replace("@QUESTION@", json.dumps(QUESTION))


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAnswerGrow(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        now = time.time()
        self.write_council({"work/s1/claim.json": {"office": "work/s1", "session": "s1", "runtime": "claude", "name": "Skills session", "since": iso(now - 86400), "beat": now, "work": "questions"}})
        body = {"question": QUESTION, "options": [{"label": "main", "description": ""}, {"label": "dev", "description": ""}], "session": "s1", "timeout": 600, "multi": False}
        status, _, answer = self.post_json("/api/decisions", body, self.local())
        self.assertEqual(status, 201, answer)
        self.decision = json.loads(answer)["id"]
        OUT.mkdir(parents=True, exist_ok=True)

    def steps(self) -> list[dict]:
        found = []
        for width, height in WIDTHS:
            at = {"width": width, "height": height, "url": None, "wait": 0}
            found += [
                {**at, "url": f"http://localhost:{self.port}/?{width}#stream/inbox", "wait": 1500, "probe": probe(LOAD), "shot": str(OUT / f"chromium-{width}-grow-empty.png")},
                {**at, "type": LONG, "probe": probe(LOOK), "shot": str(OUT / f"chromium-{width}-grow-long.png")},
                {**at, "keys": ["Enter"], "probe": probe(LOOK), "shot": None},
                {**at, "type": TWENTY, "probe": probe(LOOK), "shot": str(OUT / f"chromium-{width}-grow-capped.png")},
            ]
            if width == SENT_AT:
                found.append({**at, "probe": probe(SEND), "shot": str(OUT / f"chromium-{width}-grow-sent.png")})
        return found

    def test_chromium_the_other_answer_wraps_grows_to_eight_lines_and_sends_with_ctrl_enter(self):
        with mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive(self.steps(), self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
            self.settle(lambda: self.httpd.hub.decisions.get(self.decision)["status"] == "decided")
        (OUT / "chromium-grow.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        results = iter(data["results"])
        for width, _ in WIDTHS:
            loaded, long, entered, capped = next(results), next(results), next(results), next(results)
            with self.subTest(width=width):
                for found in (loaded, long, entered, capped):
                    self.assertNotIn("error", found, found)
                self.assertEqual(loaded["grown"]["rows"], 1, loaded)
                for part in ("field", "frame"):
                    self.assertLessEqual(abs(loaded["grown"][part] - loaded["today"][part]), 0.5, loaded)
                self.assertEqual((long["value"], long["sideways"], long["sent"], long["wide"]), (LONG, False, 0, False), long)
                self.assertGreater(long["rows"], 1, long)
                self.assertTrue(long["full"] or long["rows"] == 8, long)
                self.assertEqual((entered["value"], entered["sent"]), (f"{LONG}\n", 0), entered)
                self.assertEqual((capped["value"], capped["rows"], capped["full"], capped["sideways"], capped["wide"]), (SENT, 8, False, False, False), capped)
        self.assertTrue(long["full"], long)
        sent = next(results)
        self.assertTrue(sent["toast"].startswith("Choice:"), sent)
        self.assertEqual(sent["posted"], [[["decision", "approve", SENT]]])
        self.assertEqual(self.httpd.hub.decisions.get(self.decision)["choice"], SENT)


if __name__ == "__main__":
    unittest.main()
