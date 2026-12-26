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
from hub_support import ASK, iso
from kvb_orchestrator import batches

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-expand-fields-shots")))
SENT_AT = 1366
QUESTION = "Name the branch?"
TYPED = "first line\nsecond line"
PROBE = """(async () => {@HELPERS@@UNLABELLED@
  const posted = [];
  const send = window.fetch.bind(window);
  window.fetch = async (path, init) => {
    if (String(path) === "/api/inbox/approve") {
      posted.push(JSON.parse(init.body).items.map((item) => [item.kind, item.verb, item.label]));
    }
    return send(path, init);
  };
  const row = await until(() => all("#main .inbox-list > li").find((li) => li.textContent.includes(@QUESTION@)), 8000);
  if (!row) {
    return {error: text(document.getElementById("main"))};
  }
  const frame = row.querySelector(".option.other .mic-line");
  const toggle = frame.querySelector(".mic-expand");
  const height = (node) => Math.round(node.getBoundingClientRect().height);
  const line = {frame: height(frame), toggle: height(toggle), mic: height(frame.querySelector(".mic")), label: name(toggle), unlabelled: unlabelled(frame)};
  toggle.click();
  const area = await until(() => frame.querySelector("textarea"), 3000);
  if (!area) {
    return {error: "no textarea", line};
  }
  area.value = @TYPED@;
  area.dispatchEvent(new Event("input", {bubbles: true}));
  area.dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", bubbles: true, cancelable: true}));
  const open = {rows: area.rows, label: name(toggle), held: toggle.getAttribute("aria-disabled"), focused: document.activeElement === area, unlabelled: unlabelled(frame), wide: document.documentElement.scrollWidth > innerWidth + 1};
  if (@SEND@) {
    const shown = new Set(all("#toasts .toast"));
    area.dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", ctrlKey: true, bubbles: true, cancelable: true}));
    open.toast = await until(() => all("#toasts .toast").filter((box) => !shown.has(box)).map(text).find((entry) => entry.startsWith("Choice:")), 20000);
    open.posted = posted;
  }
  return {line, open};
})()"""
ALLOW = """(async () => {@HELPERS@@UNLABELLED@
  const posted = [];
  const send = window.fetch.bind(window);
  const json = (body, status) => new Response(JSON.stringify(body), {status, headers: {"Content-Type": "application/json"}});
  window.fetch = async (path, init) => {
    if (String(path) === "/api/rules/assist") {
      if (!init || !init.method || init.method === "GET") {
        return json({harnesses: [{name: "claude", installed: true, models: ["model-a"]}]}, 200);
      }
      posted.push(JSON.parse(init.body).message);
      return json({error: "no assistant in this test"}, 400);
    }
    return send(path, init);
  };
  await screenShown(8000);
  const card = () => document.querySelector('#main .match-stack .match-card.front[data-kind="ask"]');
  for (let tries = 0; tries < 6 && !(card() && card().querySelector("[data-allow-similar]")); tries += 1) {
    const front = document.querySelector("#main .match-stack .match-card.front");
    const id = front ? front.dataset.card : null;
    document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "q", bubbles: true, cancelable: true}));
    await until(() => {
      const now = document.querySelector("#main .match-stack .match-card.front");
      return now && now.dataset.card !== id;
    }, 3000);
  }
  if (!(card() && card().querySelector("[data-allow-similar]"))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  card().querySelector("[data-allow-similar]").click();
  const field = await until(() => document.querySelector("#sheet .allow-describe-text"), 8000);
  const frame = field ? field.closest(".mic-line") : null;
  const toggle = frame ? frame.querySelector(".mic-expand") : null;
  if (!toggle) {
    return {error: "no expand toggle on the allow message", frame: Boolean(frame)};
  }
  const height = (node) => Math.round(node.getBoundingClientRect().height);
  const line = {frame: height(frame), toggle: height(toggle), mic: height(frame.querySelector(".mic")), label: name(toggle), unlabelled: unlabelled(frame)};
  toggle.click();
  const area = await until(() => frame.querySelector("textarea"), 3000);
  if (!area) {
    return {error: "no textarea", line};
  }
  area.value = @TYPED@;
  area.dispatchEvent(new Event("input", {bubbles: true}));
  area.dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", bubbles: true, cancelable: true}));
  const open = {rows: area.rows, label: name(toggle), held: toggle.getAttribute("aria-disabled"), unlabelled: unlabelled(frame), wide: document.documentElement.scrollWidth > innerWidth + 1, sent: posted.length};
  area.dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", ctrlKey: true, bubbles: true, cancelable: true}));
  await until(() => posted.length, 5000);
  open.posted = posted;
  return {line, open};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestExpandFields(HubCase):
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
        for width, height in sorted(base.WIDTHS, key=lambda size: size[0] == SENT_AT):
            values = {"@HELPERS@": base.HELPERS, "@UNLABELLED@": base.UNLABELLED, "@QUESTION@": json.dumps(QUESTION), "@TYPED@": json.dumps(TYPED), "@SEND@": "true" if width == SENT_AT else "false"}
            script = PROBE
            for key, value in values.items():
                script = script.replace(key, value)
            found.append({"width": width, "height": height, "url": f"http://localhost:{self.port}/?{width}#stream/inbox", "wait": 1500, "probe": script, "shot": str(OUT / f"chromium-{width}-expand-other.png")})
        return found

    def test_chromium_the_other_answer_expands_keeps_its_bar_height_and_sends_two_lines_with_ctrl_enter(self):
        with mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive(self.steps(), self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
            self.settle(lambda: self.httpd.hub.decisions.get(self.decision)["status"] == "decided")
        (OUT / "chromium-expand-other.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        for found in data["results"]:
            with self.subTest(sent="posted" in found.get("open", {})):
                self.assertNotIn("error", found, found)
                line, opened = found["line"], found["open"]
                self.assertEqual((line["toggle"], line["label"], line["unlabelled"]), (line["mic"], "Expand", []), line)
                self.assertEqual((opened["rows"], opened["label"], opened["held"], opened["unlabelled"], opened["wide"]), (4, "Collapse", "false", [], False), opened)
        self.assertTrue(data["results"][-1]["open"]["toast"].startswith("Choice:"), data["results"][-1])
        self.assertEqual(data["results"][-1]["open"]["posted"], [[["decision", "approve", TYPED]]])
        self.assertEqual(self.httpd.hub.decisions.get(self.decision)["choice"], TYPED)

    def test_chromium_the_allow_message_line_expands_keeps_its_bar_height_and_sends_two_lines_with_ctrl_enter(self):
        self.create_ask({**ASK, "timeout": 600})
        steps = []
        for width, height in base.WIDTHS:
            script = ALLOW.replace("@HELPERS@", base.HELPERS).replace("@UNLABELLED@", base.UNLABELLED).replace("@TYPED@", json.dumps(TYPED))
            steps.append({"width": width, "height": height, "url": f"http://localhost:{self.port}/?{width}-allow#tasks/match", "wait": 1500, "probe": script, "shot": str(OUT / f"chromium-{width}-expand-allow.png")})
        data = self.drive(steps, None, "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        (OUT / "chromium-expand-allow.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error and "400" not in error], [])
        for (width, _), found in zip(base.WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                line, opened = found["line"], found["open"]
                self.assertEqual((line["toggle"], line["label"], line["unlabelled"]), (line["mic"], "Expand", []), line)
                self.assertEqual((opened["rows"], opened["label"], opened["held"], opened["unlabelled"], opened["wide"], opened["sent"]), (4, "Collapse", "true", [], False, 0), opened)
                self.assertEqual(opened["posted"], [TYPED], opened)


if __name__ == "__main__":
    unittest.main()
