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

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "job-log-shots")))
JOB = "gate-9-1700000000000000009"
SECRET = "plain-job-secret"
PROBE = """(async () => {@HELPERS@
  navigator.credentials.get = @SIGNS@ ? navigator.credentials.get.bind(navigator.credentials) : () => Promise.reject(new DOMException("The operator canceled.", "NotAllowedError"));
  const posted = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (/[/]api[/]queue[/]log[/]/.test(String(path))) {
      posted.push(String(path).replace(/^.*[/]api[/]queue[/]/, ""));
    }
    return send(path, init);
  };
  const opener = await until(() => document.querySelector('button.linkish[title="Open work/feature"]'), 8000);
  if (!opener) {
    return {error: text(document.getElementById("main"))};
  }
  opener.click();
  const chip = await until(() => document.querySelector(".sheet-box .joblog-pick"), 8000);
  if (!chip) {
    return {error: text(document.querySelector(".sheet-box"))};
  }
  chip.click();
  const term = () => document.querySelector(".sheet-box .joblog-term");
  const lines = () => all(".sheet-box .joblog-line").map(text);
  const before = {blurred: term().classList.contains("blurred"), leaked: document.body.textContent.includes("@SECRET@")};
  document.querySelector(".sheet-box .joblog-unblur").click();
  if (!@SIGNS@) {
    await rest();
    return {before, after: {blurred: term().classList.contains("blurred"), leaked: document.body.textContent.includes("@SECRET@")}, posted};
  }
  await until(() => !term().classList.contains("blurred") && lines().some((line) => line.includes("@SECRET@")), 15000);
  const red = all(".sheet-box .joblog-line .ansi-fg-red").map(text);
  const ticks = () => lines().filter((line) => line.startsWith("tick ")).length;
  const newer = async (when) => {
    const [seen, start] = [ticks(), performance.now()];
    await need(`a new line of the job ${when}`, () => ticks() > seen);
    return Math.round(performance.now() - start);
  };
  const streamed = await newer("after the first read");
  document.querySelector(".sheet-box .joblog-pause").click();
  const box = document.querySelector(".sheet-box .joblog-lines");
  box.scrollTop = 0;
  await newer("while the view is paused");
  const paused = box.scrollTop;
  document.querySelector(".sheet-box .joblog-jump").click();
  const jumped = box.scrollTop + box.clientHeight >= box.scrollHeight - 2;
  document.querySelector(".sheet-box .sheet-head button").click();
  await rest();
  return {before, red, streamed, paused, jumped, posted};
})()"""


def probe(signs: bool) -> str:
    return PROBE.replace("@HELPERS@", base.HELPERS).replace("@SIGNS@", "true" if signs else "false").replace("@SECRET@", SECRET)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestJobLogTerminal(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        entry = {"id": "gate-9", "kind": "gate", "task": "work/feature", "workdir": "/repo", "session": "s1", "name": "Skills", "status": "active",
                 "enqueued": now - 120, "granted": now - 100, "cmd": "make test", "log": JOB}
        (self.council / "queue.json").write_text(json.dumps({"seq": 9, "entries": [entry]}), encoding="utf-8")
        logs = self.council / "logs"
        logs.mkdir(exist_ok=True)
        self.log = logs / f"{JOB}.log"
        self.log.write_text(f"\x1b[31mfailed one\x1b[0m\n{SECRET}\n", encoding="utf-8")
        self.ticks = 0
        self.beside(self.tick)

    def tick(self) -> None:
        self.ticks += 1
        if self.ticks % 3 == 0:
            with self.log.open("a", encoding="utf-8") as handle:
                handle.write(f"tick {self.ticks}\n")

    def steps(self, signs: bool) -> list[dict]:
        name = "unblurred" if signs else "canceled"
        return [{"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/#tasks/list", "probe": probe(signs), "shot": str(OUT / f"chromium-{name}.png")}]

    def test_the_task_sheet_shows_a_blurred_terminal_and_streams_new_lines_within_2_s_after_the_passkey(self):
        data = self.drive(self.steps(True), self.authenticator())
        (OUT / "chromium-job-log.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        [found] = data["results"]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["before"], {"blurred": True, "leaked": False})
        self.assertEqual(found["red"], ["failed one"])
        self.assertLessEqual(found["streamed"], 2000)
        self.assertEqual(found["paused"], 0)
        self.assertTrue(found["jumped"])
        self.assertEqual(found["posted"][:3], ["log/sign", "log/open", "log/read"])
        self.assertEqual(found["posted"][-1], "log/close")

    def test_a_canceled_passkey_keeps_the_terminal_blurred_and_fetches_no_log(self):
        data = self.drive(self.steps(False), self.authenticator())
        [found] = data["results"]
        self.assertEqual(found["before"], {"blurred": True, "leaked": False})
        self.assertEqual(found["after"], {"blurred": True, "leaked": False})
        self.assertEqual(found["posted"], ["log/sign"])


if __name__ == "__main__":
    unittest.main()
