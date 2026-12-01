"""Requirements 126 and 134 E2E: a Match spec approves, comments on and closes fixture items, and approves and merges a walked PR, with a stubbed passkey and a stub gh."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from github_support import FIXTURES
from hub_case import HubCase
from hub_support import RUNNER
from kvb_orchestrator import github
from test_hub_github_actions import (
    BUS,
    HEAD,
    NOTIFY,
    OWNERS,
    REPO,
    STUB,
    answers,
    github_sources,
)

OUT = Path(os.environ.get("E2E_OUT", "/tmp/hub-match-github-actions-shots"))
ACT = """(async () => {@HELPERS@
  const front = () => document.querySelector("#main .match-deck .match-card.front");
  const key = (name) => {
    document.activeElement.blur();
    return document.body.dispatchEvent(new KeyboardEvent("keydown", {key: name, bubbles: true, cancelable: true}));
  };
  const wide = () => document.documentElement.scrollWidth > innerWidth + 1;
  if (!(await until(() => front() && front().dataset.card === "gh:infinito-nexus/core#301", 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const actions = all("#main .gh-act-rows button").map(text);
  key("d");
  const approved = Boolean(await until(() => document.querySelector('#main .gh-action-state[data-action="approve"]'), 10000));
  for (let turn = 0; turn < 6 && front().dataset.card !== "gh:infinito-nexus/core#400"; turn += 1) {
    key("w");
    await sleep(600);
  }
  const issue = front().dataset.card;
  key("d");
  await until(() => document.querySelector(".gh-body"), 4000);
  const field = document.querySelector(".gh-body");
  field.value = "reply @alice";
  field.dispatchEvent(new Event("input", {bubbles: true}));
  document.querySelector(".gh-body-send").click();
  const commented = Boolean(await until(() => document.querySelector('#main .gh-action-state[data-action="comment"]'), 10000));
  return {actions, approved, issue, commented, wide: wide()};
})()"""
CLOSE = """(async () => {@HELPERS@
  const front = () => document.querySelector("#main .match-deck .match-card.front");
  const key = (name) => {
    document.activeElement.blur();
    return document.body.dispatchEvent(new KeyboardEvent("keydown", {key: name, bubbles: true, cancelable: true}));
  };
  await until(() => front(), 8000);
  for (let turn = 0; turn < 6 && front().dataset.card !== "gh:infinito-nexus/core#400"; turn += 1) {
    key("w");
    await sleep(600);
  }
  await until(() => document.querySelector('#main .gh-action-state[data-action="comment"][data-status="done"]'), 10000);
  key("a");
  await until(() => document.querySelector(".gh-body"), 4000);
  document.querySelector(".gh-body-send").click();
  const closed = Boolean(await until(() => document.querySelector('#main .gh-action-state[data-action="close"]'), 10000));
  return {issue: front().dataset.card, closed, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
GREEN = """(async () => {@HELPERS@
  const front = () => document.querySelector("#main .match-card.front");
  const key = (name) => {
    document.activeElement.blur();
    return document.body.dispatchEvent(new KeyboardEvent("keydown", {key: name, bubbles: true, cancelable: true}));
  };
  const green = () => {
    const button = document.querySelector("#main .gh-actions .match-accept");
    return {label: text(button), title: button.title, merges: front().dataset.merges};
  };
  if (!(await until(() => front() && front().dataset.card === "gh:infinito-nexus/core#301", 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  const found = {};
  if (@WALK@) {
    key("Enter");
    await sleep(400);
    found.focus = document.querySelector("#main .match-stack").dataset.focus;
    key("d");
    await sleep(400);
    key("d");
    await sleep(400);
    const summary = front().querySelector(".match-focus-summary");
    found.summary = summary ? text(summary.querySelector(".match-focus-decide")) : null;
    key("Escape");
    await sleep(400);
  }
  found.green = green();
  key("d");
  found.state = Boolean(await until(() => document.querySelector(`#main .gh-action-state[data-action="${@WALK@ ? "merge" : "approve"}"]`), 10000));
  found.wide = document.documentElement.scrollWidth > innerWidth + 1;
  return found;
})()"""


def probe(template: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMatchGithubActions(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        folder = self.kept / github.GITHUB
        folder.mkdir(parents=True, exist_ok=True)
        data = json.loads((FIXTURES / "match.json").read_text(encoding="utf-8"))
        next(item for item in data["prs"] if item["number"] == 301)["sha"] = HEAD
        self.sample = folder / github.GITHUB_FILE
        self.sample.write_text(json.dumps({**data, "owners": ["infinito-nexus", "kevinveenbirkenbach"]}), encoding="utf-8")
        self.stub = self.outside / "gh"
        self.stub.write_text(STUB, encoding="utf-8")
        self.stub.chmod(0o755)
        (self.outside / "answers.json").write_text(json.dumps({key: list(value) for key, value in answers(HEAD, False).items()}), encoding="utf-8")
        self.notify = self.outside / "notify-send"
        self.notify.write_text(NOTIFY.replace("{answer}", "allow"), encoding="utf-8")
        self.notify.chmod(0o755)
        self.sources = self.outside / "github-sources.json"
        self.sources.write_text(json.dumps({**github_sources.HOST_DEFAULTS, "owners": OWNERS}), encoding="utf-8")

    def run_runner_once(self) -> None:
        trust = ["--approvers", str(self.approvers), "--replay", str(self.replay / "runner.json"), "--state", str(self.state)]
        forge = ["--github", str(self.sample), "--gh", str(self.stub), "--sources", str(self.sources), "--notify", str(self.notify)]
        command = [sys.executable, str(RUNNER), "--port", str(self.port), "--interval", "0.1", *trust, *forge, "--once"]
        done = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False, env={**os.environ, "HOME": str(self.outside), **BUS})
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_chromium_approves_comments_on_and_closes_fixture_items_at_desktop_and_phone_width(self):
        OUT.mkdir(parents=True, exist_ok=True)
        local = f"http://localhost:{self.port}/"
        for turn, (width, height) in enumerate(((1366, 900), (390, 844))):
            with self.subTest(width=width):
                self.httpd.hub.jobs.keep(lambda job: False)
                step = {"width": width, "height": height, "url": f"{local}?{width}#tasks/match", "wait": 1500, "probe": probe(ACT), "shot": str(OUT / f"chromium-{width}-actions.png")}
                # Trip-wire: every drive starts a fresh virtual authenticator, and the hub refuses a signature counter that did not grow past the last width's.
                passkey = {**self.authenticator(), "signCount": 100 * turn}
                data = self.drive([step], passkey, "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
                (OUT / f"chromium-{width}-actions.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
                result = data["results"][0]
                self.assertNotIn("error", result, result)
                self.assertEqual(result["actions"], ["Request changes", "Later", "Approve", "Merge", "Open", "Read", "Labels"], result)
                self.assertEqual((result["approved"], result["issue"], result["commented"], result["wide"]), (True, "gh:infinito-nexus/core#400", True, False), result)
                self.run_runner_once()
                closing = {**step, "probe": probe(CLOSE), "shot": str(OUT / f"chromium-{width}-close.png")}
                data = self.drive([closing], {**passkey, "signCount": 100 * turn + 50}, "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
                result = data["results"][0]
                self.assertEqual(result, {"issue": "gh:infinito-nexus/core#400", "closed": True, "wide": False}, result)
                jobs = sorted(self.httpd.hub.jobs.listed(), key=lambda job: job["created_ts"])
                self.assertEqual([(item["action"], item["number"]) for job in jobs for item in job["items"]], [("approve", 301), ("comment", 400), ("close", 400)])
                self.run_runner_once()
                self.assertEqual([job["status"] for job in sorted(self.httpd.hub.jobs.listed(), key=lambda job: job["created_ts"])], ["done", "done", "done"])
        calls = [json.loads(line) for line in (self.outside / "calls.jsonl").read_text(encoding="utf-8").splitlines()]
        writes = [(call["argv"][2], call["argv"][3]) for call in calls if call["argv"][1] == "--method"]
        self.assertEqual(writes[:3], [("POST", f"repos/{REPO}/pulls/301/reviews"), ("POST", f"repos/{REPO}/issues/400/comments"), ("PATCH", f"repos/{REPO}/issues/400")])

    def test_chromium_green_approves_an_unwalked_pr_and_approves_and_merges_a_walked_one_at_desktop_and_phone_width(self):
        OUT.mkdir(parents=True, exist_ok=True)
        local = f"http://localhost:{self.port}/"
        for turn, (width, height) in enumerate(((1366, 900), (390, 844))):
            with self.subTest(width=width):
                self.httpd.hub.jobs.keep(lambda job: False)
                found = {}
                for index, walk in enumerate(("false", "true")):
                    step = {"width": width, "height": height, "url": f"{local}?{width}#tasks/match", "wait": 1500, "probe": probe(GREEN).replace("@WALK@", walk), "shot": str(OUT / f"chromium-{width}-green-{walk}.png")}
                    # Trip-wire: every drive starts a fresh virtual authenticator, and the hub refuses a signature counter that did not grow past the last drive's.
                    data = self.drive([step], {**self.authenticator(), "signCount": 100 * turn + 50 * index}, "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
                    (OUT / f"chromium-{width}-green-{walk}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
                    found[walk] = data["results"][0]
                    self.assertNotIn("error", found[walk], found[walk])
                    self.run_runner_once()
                unwalked, walked = found["false"], found["true"]
                self.assertEqual((unwalked["green"]["label"], unwalked["green"]["merges"], unwalked["state"], unwalked["wide"]), ("Approve", "false", True, False), unwalked)
                self.assertIn("Approve with one passkey", unwalked["green"]["title"])
                self.assertEqual((walked["focus"], walked["summary"]), ("true", "Approve + merge"), walked)
                self.assertEqual((walked["green"]["label"], walked["green"]["merges"], walked["state"], walked["wide"]), ("Approve + merge", "true", True, False), walked)
                self.assertIn("Approve + merge with one passkey", walked["green"]["title"])
                jobs = sorted(self.httpd.hub.jobs.listed(), key=lambda job: job["created_ts"])
                self.assertEqual([[(item["action"], item["number"]) for item in job["items"]] for job in jobs], [[("approve", 301)], [("approve", 301), ("merge", 301)]])
                self.assertEqual([job["status"] for job in jobs], ["done", "done"], [job["output"] for job in jobs])
        calls = [json.loads(line) for line in (self.outside / "calls.jsonl").read_text(encoding="utf-8").splitlines()]
        writes = [(call["argv"][2], call["argv"][3]) for call in calls if call["argv"][1] == "--method"]
        review, merge = ("POST", f"repos/{REPO}/pulls/301/reviews"), ("PUT", f"repos/{REPO}/pulls/301/merge")
        self.assertEqual(writes, [review, review, merge] * 2)
        self.assertEqual((self.outside / "notified.txt").read_text(encoding="utf-8").count("--wait"), 2)


if __name__ == "__main__":
    unittest.main()
