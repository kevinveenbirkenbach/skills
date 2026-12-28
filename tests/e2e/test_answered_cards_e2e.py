from __future__ import annotations

import json
import os
import shutil
import sys
import time
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_e2e_kit import OUT
from hub_support import ASK, OPTIONS
from kvb_orchestrator.records import digest

ROW = {"workdir": "/repo", "description": "the gate is green", "check": "decision", "options": OPTIONS, "recommended": "Merge now", "status": "queued", "roles": {"Operator": "R", "Skills session": "A"}}
PICKED = "Merge the hub now?"
OPEN = "Merge the radio now?"
PROBE = """(async () => {@HELPERS@
  const rowOf = (task) => all("#main .feed > li.k-operator").find((li) => (li.dataset.item || "").endsWith(`/operator:${task}`));
  const seen = (li) => ({answered: li.hasAttribute("data-answered"), grey: getComputedStyle(li).filter, options: all(".options button.option", li).length, pills: all(".msg-meta .pill", li).map(text), actions: all(".line-actions button", li).length});
  const found = {};
  for (const [key, task] of [["picked", "operator/picked"], ["open", "operator/open"]]) {
    const row = await wholeEntry(await untilPaged(() => rowOf(task), 10000));
    if (!row) {
      return {error: text(document.getElementById("main"))};
    }
    found[key] = seen(row);
  }
  return found;
})()"""
REASON = "run the gate first"
LIVE = "make count"
END = "e2e-end-the-job"
WATCH_MS = 9000
OUTCOMES = """(async () => {@HELPERS@
  await screenShown(8000);
  await streamShowsAll();
  await rest();
  const ids = @IDS@;
  const rowOf = ([kind, id]) => all(`#main .feed > li.k-${kind}`).find((li) => (li.dataset.item || "").endsWith(`/${kind}:${id}`));
  const seen = (li) => ({pills: all(".msg-meta .pill", li).map(text), reason: text(li.querySelector(".text.reason")), waiting: li.classList.contains("waiting")});
  const found = {};
  for (const [key, ref] of Object.entries(ids)) {
    const row = await wholeEntry(await untilPaged(() => rowOf(ref), 10000));
    if (!row) {
      return {error: text(document.getElementById("main")).slice(0, 300)};
    }
    found[key] = seen(row);
  }
  return found;
})()"""
POLLS = """() => {
  window.e2ePolls = 0;
  const fetched = window.fetch.bind(window);
  window.fetch = (input, init) => {
    const answer = fetched(input, init);
    if (String(input && input.url ? input.url : input).startsWith("/api/state")) {
      answer.then(() => {
        window.e2ePolls += 1;
      }, () => null);
    }
    return answer;
  };
}"""
RUNNING = """(async () => {@HELPERS@
  await screenShown(8000);
  const row = () => all("#main .feed > li.k-operator").find((li) => (li.dataset.item || "").endsWith("/operator:operator/live"));
  const out = () => (row() ? row().querySelector(".console .console-out") : null);
  await wholeEntry(await untilPaged(row, 15000));
  if (!(await until(() => out() && out().textContent.includes("line 1"), 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const watched = async () => {
    const polls = window.e2ePolls;
    await dwell(@WATCH@, "the polls of the state are counted over this time");
    return window.e2ePolls - polls;
  };
  const kept = row();
  const first = out().textContent;
  const running = await watched();
  const grown = out() ? out().textContent : null;
  const same = row() === kept;
  await fetch("/api/tts", {method: "POST", headers: {"X-Kvb-Orchestrator": "1", "Content-Type": "application/json"}, body: JSON.stringify({text: "@END@", voice: ""}), cache: "no-store"});
  const ended = Boolean(await until(() => row() && row().querySelector('.console[data-status="done"]'), 20000));
  await rest();
  return {first, grown, same, running, ended, after: await watched()};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAnsweredCards(base.OrchestratorE2ECase):
    def test_chromium_greys_an_answered_decision_row_without_options_or_actions_and_keeps_an_open_one(self):
        self.write_council({"rasci.json": {"operator/picked": {**ROW, "title": PICKED}, "operator/open": {**ROW, "title": OPEN}}})
        self.httpd.hub.answers.insert("operator/picked", {"sha256": digest(PICKED), "label": "Wait", "message": "m-1"})
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/#stream", "probe": PROBE.replace("@HELPERS@", base.HELPERS), "shot": self.shot("1366-answered-cards")}
        data = self.drive([step], None)
        (OUT / "chromium-answered-cards.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        picked, opened = found["picked"], found["open"]
        self.assertEqual((picked["answered"], picked["options"], picked["actions"], picked["pills"][-2:]), (True, 0, 0, ["decided", "Wait"]), picked)
        self.assertIn("grayscale(1)", picked["grey"])
        self.assertEqual((opened["answered"], opened["options"], opened["grey"]), (False, 2, "none"), opened)
        self.assertGreater(opened["actions"], 0, opened)

    def errors(self, data: dict) -> list[str]:
        return [error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error]

    def test_chromium_keeps_granted_declined_and_answered_items_in_the_stream_with_their_outcome(self):
        asks = {name: self.create_ask({**ASK, "command": f"make {name}", "timeout": 3600}) for name in ("granted", "declined", "open")}
        self.assertTrue(self.httpd.hub.asks.decide(asks["granted"], {"status": "allowed", "proof": None})[1])
        self.assertTrue(self.httpd.hub.asks.decide(asks["declined"], {"status": "denied", "proof": None, "channel": "post", "reason": REASON, "to": "Skills session"})[1])
        decision = self.tool("decision_request", {"question": "Merge the stream now?", "options": OPTIONS, "agent": "Skills", "recommended": ""})["structuredContent"]["id"]
        self.assertTrue(self.httpd.hub.decisions.decide(decision, {"status": "decided", "choice": "Wait"})[1])
        ids = {**{name: ["ask", ask] for name, ask in asks.items()}, "answered": ["decision", decision]}
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/#stream", "probe": OUTCOMES.replace("@HELPERS@", base.HELPERS).replace("@IDS@", json.dumps(ids)), "shot": self.shot("1366-stream-outcomes")}
        data = self.drive([step], None)
        (OUT / "chromium-stream-outcomes.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(self.errors(data), [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual({name: (seen["pills"][1], seen["reason"], seen["waiting"]) for name, seen in found.items() if name != "answered"}, {
            "granted": ("granted", None, False),
            "declined": ("declined", REASON, False),
            "open": ("open", None, True),
        }, found)
        self.assertEqual((found["answered"]["pills"][-2:], found["answered"]["waiting"]), (["decided", "Wait"], False), found)

    def test_chromium_a_running_row_repaints_its_stream_output_in_place_and_polls_fast_only_until_its_job_ends(self):
        row = {"title": LIVE, "workdir": str(self.outside), "description": "counts", "check": "manual", "status": "queued", "roles": {"Operator": "R", "Skills session": "A"}}
        self.write_council({"rasci.json": {"operator/live": row}})
        now = time.time()
        jobs = self.httpd.hub.jobs
        job = jobs.add({"task": "operator/live", "command": LIVE, "directory": str(self.outside), "sha256": "", "status": "running", "proof": None, "code": None, "output": "line 1\n", "created_ts": now - 5, "started": now - 4, "finished": None, "dismissed": False})
        start = time.monotonic()

        def grow() -> None:
            if jobs.get(job["id"])["status"] == "running":
                lines = min(200, 1 + int((time.monotonic() - start) * 2))
                jobs.change(job["id"], {"output": "".join(f"line {number}\n" for number in range(1, lines + 1))})

        def synthesize(body: bytes, admit: Callable[[str], None]) -> bytes:
            if json.loads(body)["text"] == END:
                jobs.change(job["id"], {"status": "done", "code": 0, "finished": time.time()})
            return base.tone(1, 8000)

        patch = mock.patch.object(self.httpd.hub.speech, "synthesize", synthesize)
        patch.start()
        self.addCleanup(patch.stop)
        self.beside(grow)
        probe = RUNNING.replace("@HELPERS@", base.HELPERS).replace("@END@", END).replace("@WATCH@", str(WATCH_MS))
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/#stream", "probe": probe, "shot": self.shot("1366-stream-live-output")}
        data = self.drive([step], None, init=POLLS)
        (OUT / "chromium-stream-live-output.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(self.errors(data), [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertTrue(found["same"], found)
        self.assertTrue(found["grown"].startswith(found["first"]), found)
        self.assertGreater(len(found["grown"].splitlines()), len(found["first"].splitlines()), found)
        self.assertTrue(found["ended"], found)
        self.assertLessEqual(found["after"], 1, found)
        self.assertGreater(found["running"], found["after"] + 1, found)


if __name__ == "__main__":
    unittest.main()
