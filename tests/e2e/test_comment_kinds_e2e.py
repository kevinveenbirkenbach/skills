from __future__ import annotations

import html
import json
import os
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_line_comments_e2e as comments
from kvb_orchestrator import batches, skill_scripts

TITLE = "feat: comment kinds"
AGENT = "Skills session"
NOTE = "rename the helper"
FILES = ("src/app.py", "src/view.js")
KINDS = """(async () => {@HELPERS@@UNLABELLED@
  const posted = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (["/api/sign", "/api/inbox/approve", "/api/followups/sign", "/api/followups", "/api/messages"].includes(String(path))) {
      posted.push(String(path));
    }
    return send(path, init);
  };
  const row = () => document.querySelector('#main .inbox-list > li[data-ref="@REVIEW@"]');
  const grant = () => row() && row().querySelector(":is(.item-actions, .code-foot) button.primary");
  const gate = () => ({disabled: grant().disabled, label: grant().getAttribute("aria-label")});
  const pressed = (root) => all(".line-kinds button", root).filter((button) => button.getAttribute("aria-pressed") === "true").map(text);
  const chips = () => all("#sheet tr.match-mark .line-kind").map(text);
  if (!(await until(row, 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  row().querySelector(".headline").click();
  const lines = () => all("#sheet .review-file[data-path='src/app.py'] tr[data-line]");
  if (!(await until(() => lines().length, 8000))) {
    return {error: text(document.getElementById("sheet"))};
  }
  all("#sheet .review-file").forEach((file) => {
    file.open = true;
  });
  await sleep(200);
  const cell = lines()[2].querySelector("td.code");
  const box = cell.getBoundingClientRect();
  cell.dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true, clientX: box.left + 4, clientY: box.top + 4}));
  const field = () => document.querySelector("#sheet tr.match-comment");
  if (!(await until(field, 4000))) {
    return {error: "no comment field"};
  }
  const fresh = {pressed: pressed(field()), kinds: all(".line-kinds button", field()).map(text), unlabelled: unlabelled(field())};
  const save = async (kind, words) => {
    all(".line-kinds button", field()).find((button) => text(button) === kind).click();
    if (words !== null) {
      field().querySelector("textarea").value = words;
    }
    all("button", field()).find((button) => name(button) === "Save comment").click();
    await until(() => !field() && document.querySelector("#sheet tr.match-mark"), 4000);
    await sleep(200);
    return {chips: chips(), gate: gate()};
  };
  const edit = async () => {
    document.querySelector("#sheet tr.match-mark .match-mark-edit").click();
    await until(field, 4000);
    return pressed(field());
  };
  const blocker = await save("Blocker", "@NOTE@");
  const editedFrom = await edit();
  const followup = await save("Follow-up", null);
  const editedBack = await edit();
  const back = await save("Blocker", null);
  await edit();
  const again = await save("Follow-up", null);
  document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "Escape", bubbles: true}));
  await until(() => document.getElementById("sheet").hidden, 4000);
  const list = all(".feedback-list li.line-mark .line-kind", row()).map(text);
  grant().click();
  await until(() => posted.includes("/api/followups"), 15000);
  await sleep(1200);
  return {fresh, blocker, editedFrom, followup, editedBack, back, again, list, posted, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
TASKS = """(async () => {@HELPERS@
  await screenShown(8000);
  const found = await until(() => all("#main .task-list > li").find((li) => li.textContent.includes("@TASK@")), 8000);
  return found ? {task: text(found), wide: document.documentElement.scrollWidth > innerWidth + 1} : {error: text(document.getElementById("main")).slice(0, 400)};
})()"""


def review_page() -> str:
    sections = []
    for path in FILES:
        rows = "".join(f'<tr class="add"><td class="num"></td><td class="num">{line}</td><td class="sign">+</td><td class="code">{html.escape(path)} line {line}</td></tr>' for line in range(1, 6))
        sections.append(f'<details class="file" data-path="{path}"><summary><span class="badge added" title="added">A</span><span class="path">{path}</span>'
                        f'<span class="stat"><span class="add">+5</span><span class="del">&minus;0</span></span></summary><table class="diff"><tbody>{rows}</tbody></table></details>')
    return f'<!DOCTYPE html><html><body><section class="group" id="staged" data-files="2">{"".join(sections)}</section></body></html>'


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestCommentKinds(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        arguments = {**self.arguments(TITLE, "", self.page("kinds.html", review_page())), "worktree": "/repo/.worktrees/feature/kinds", "branch": "feature/kinds", "agent": AGENT, "diff": comments.review_diff()}
        result = self.tool("review_request", arguments)
        self.assertFalse(result["isError"], result)
        self.review = result["structuredContent"]["id"]
        self.task = f"follow/{self.review}-1"

    def probe(self, template: str) -> str:
        values = {"@HELPERS@": base.HELPERS, "@UNLABELLED@": base.UNLABELLED, "@REVIEW@": f"review:{self.review}", "@NOTE@": NOTE, "@TASK@": self.task}
        for key, value in values.items():
            template = template.replace(key, value)
        return template

    def register_rasci_runs(self) -> list[list[str]]:
        """Returns:
            The rasci.py runs the hub made for follow-ups, each written into
            the test council's register as rasci.py set writes it, so Tasks
            lists the task.
        """
        runs = [args for script, args in self.scripts.calls if script == skill_scripts.RASCI and args[1].startswith("follow/")]
        rows = {}
        for args in runs:
            fields = dict(part.removeprefix("--").split("=", 1) for part in args[2:])
            rows[args[1]] = {"roles": {}, "title": fields["title"], "worker": fields["worker"], "status": fields["status"], "refs": [fields["ref"]]}
        (self.council / "rasci.json").write_text(json.dumps(rows), encoding="utf-8")
        return runs

    def test_chromium_a_blocker_greys_grant_a_follow_up_frees_it_and_shows_in_tasks_after_the_grant(self):
        local = f"http://localhost:{self.port}/"
        with mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive([{"width": 1366, "height": 768, "url": f"{local}?kinds#stream/inbox", "wait": 1200, "probe": self.probe(KINDS), "shot": self.shot("chromium-1366-comment-kinds")}], self.authenticator())
            (base.OUT / "chromium-comment-kinds.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
            self.settle(lambda: self.status(self.review) == "approved")
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["fresh"], {"pressed": ["Blocker"], "kinds": ["Blocker", "Follow-up", "Feedback"], "unlabelled": []})
        self.assertEqual(found["blocker"], {"chips": ["Blocker"], "gate": {"disabled": True, "label": "Grant (1 blocker)"}})
        self.assertEqual((found["editedFrom"], found["editedBack"]), (["Blocker"], ["Follow-up"]))
        self.assertEqual(found["followup"], {"chips": ["Follow-up"], "gate": {"disabled": False, "label": "Grant"}})
        self.assertEqual(found["back"], {"chips": ["Blocker"], "gate": {"disabled": True, "label": "Grant (1 blocker)"}})
        self.assertEqual(found["again"], {"chips": ["Follow-up"], "gate": {"disabled": False, "label": "Grant"}})
        self.assertEqual(found["list"], ["Follow-up"])
        self.assertEqual(found["posted"], ["/api/sign", "/api/inbox/approve", "/api/followups/sign", "/api/followups"])
        self.assertFalse(found["wide"])
        runs = self.register_rasci_runs()
        self.assertEqual([args[:2] for args in runs], [["set", self.task]])
        self.assertIn(f"--title=src/app.py:3: {NOTE}", runs[0])
        calls = [args for script, args in self.scripts.calls if script == skill_scripts.RADIO and args[:2] == ["send", "call"] and "Follow-ups of the granted review" in args[-1]]
        self.assertEqual(len(calls), 1, calls)
        self.assertIn(f"{self.task} src/app.py:3: {NOTE}", calls[0][-1])
        tasks = self.drive([{"width": 1366, "height": 768, "url": f"{local}?kinds-tasks#tasks/list", "wait": 1500, "probe": self.probe(TASKS), "shot": self.shot("chromium-1366-comment-kinds-tasks")}], None)
        shown = tasks["results"][0]
        self.assertNotIn("error", shown, shown)
        self.assertIn(self.task, shown["task"])
        self.assertFalse(shown["wide"])


if __name__ == "__main__":
    unittest.main()
