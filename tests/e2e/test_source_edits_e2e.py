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
import test_steady_marks_e2e as marks
from hub_case import HubCase
from kvb_orchestrator import github, openproject
from openproject_support import Stub, client, keyring, write_config
from test_openproject_board_e2e import SAMPLE

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-source-edit-shots")))
SAMPLED = 1_795_000_000
REPO = "o/r"
WIDTHS = [size for size in base.WIDTHS if size[0] in (1920, 390)]
MEMBERS = """
  const members = async () => {
    const item = await until(() => document.querySelector('[data-funnel-widget="tasks/board"][data-funnel-item="members"]'), 15000);
    if (item && item.getAttribute("aria-pressed") !== "true") {
      item.click();
      await rest();
    }
  };
  await members();
"""
EDIT = """(async () => {@HELPERS@@MEMBERS@
  const card = await untilPaged(() => document.querySelector('#main .gh-board-card[data-github="o/r#4"]'), 15000);
  if (!card) {
    return {error: text(document.getElementById("main"))};
  }
  cardAction('#main .gh-board-card[data-github="o/r#4"]', "Edit");
  const popup = await until(() => document.querySelector('#popup .src-popup[data-src="github:o/r#4"]'), 8000);
  await until(() => !text(popup.querySelector(".src-wait")), 15000);
  const field = (key) => popup.querySelector(`[data-source-field="${key}"]`);
  const type = (node, value) => {
    node.value = value;
    node.dispatchEvent(new Event("input", {bubbles: true}));
  };
  type(field("title"), "Fix OP#124 docs, edited");
  type(field("labels"), "docs, ux");
  popup.querySelector('[data-src-action="save"]').click();
  const saved = await until(() => all("#toasts .toast").map(text).find((entry) => entry.startsWith("Signed: Save")), 20000);
  const reply = popup.querySelector("textarea.src-reply");
  type(reply, "Thanks, merged soon");
  popup.querySelector('[data-src-action="reply"]').click();
  const replied = await until(() => all("#toasts .toast").map(text).find((entry) => entry.startsWith("Signed: Reply")), 20000);
  const thread = all("#popup .src-thread li").map(text);
  document.querySelector("#popup .popup-head button").click();
  document.getElementById("task-new").click();
  const fresh = await until(() => document.querySelector('#popup .src-popup[data-src="new"]'), 8000);
  type(fresh.querySelector('[data-src-new="title"]'), "New issue from the hub");
  fresh.querySelector('[data-src-action="create"]').click();
  const created = await until(() => all("#toasts .toast").map(text).find((entry) => entry.startsWith("Signed: Create")), 20000);
  return {saved, replied, created, thread, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
DRAG = """(async () => {@HELPERS@@MEMBERS@
  const cell = (column) => document.querySelector(`#main .kanban-cell[data-column="${column}"]`);
  const drag = async (card, column) => {
    const data = new DataTransfer();
    card.dispatchEvent(new DragEvent("dragstart", {bubbles: true, dataTransfer: data}));
    cell(column).dispatchEvent(new DragEvent("dragover", {bubbles: true, cancelable: true, dataTransfer: data}));
    cell(column).dispatchEvent(new DragEvent("drop", {bubbles: true, cancelable: true, dataTransfer: data}));
    await rest();
  };
  const find = (selector) => untilPaged(() => document.querySelector(selector), 15000);
  const [pr, wp] = ['#main .gh-board-card[data-github="o/r#4"]', '#main .source-card[data-source-task="OP#123"]'];
  if (!(await find(pr)) || !(await find(wp))) {
    return {error: text(document.getElementById("main"))};
  }
  await drag(await find(pr), "done");
  const refused = await until(() => all("#toasts .toast").map(text).find((entry) => entry.includes("not moved")), 8000);
  await drag(await find(pr), "review");
  const moved = await until(() => all("#toasts .toast, [data-undo]").map(text).find((entry) => entry.includes("Move")), 20000);
  await drag(await find(wp), "review");
  const wpMoved = await e2eWaits.until(() => all("[data-undo]").some((node) => text(node).includes("OP#123")), 20000);
  return {refused, moved, wpMoved: Boolean(wpMoved)};
})()"""
LINK = """(async () => {@HELPERS@
  const card = await untilPaged(() => document.querySelector('#main .gh-board-card[data-github="o/r#6"]'), 15000);
  if (!card) {
    return {error: text(document.getElementById("main"))};
  }
  cardAction('#main .gh-board-card[data-github="o/r#6"]', "Edit");
  const popup = await until(() => document.querySelector('#popup .src-popup[data-src="github:o/r#6"]'), 8000);
  const pick = popup.querySelector("[data-src-link]");
  pick.value = "OP#123";
  pick.dispatchEvent(new Event("change", {bubbles: true}));
  popup.querySelector('[data-src-action="link"]').click();
  const linked = await until(() => all("#toasts .toast").map(text).find((entry) => entry.startsWith("Signed: Link")), 20000);
  popup.querySelector('[data-src-action="unlink"]').click();
  const unlinked = await until(() => all("#toasts .toast").map(text).find((entry) => entry.startsWith("Signed: Unlink")), 20000);
  return {linked, unlinked, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""


def probe(template: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS).replace("@MEMBERS@", MEMBERS)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestSourceEdits(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    beside = base.OrchestratorE2ECase.beside

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.seen: dict[str, dict] = {}
        self.beside(self.drain)
        folder = self.kept / github.GITHUB
        folder.mkdir(parents=True, exist_ok=True)
        (folder / github.GITHUB_FILE).write_text(json.dumps(SAMPLE), encoding="utf-8")
        op_folder = self.kept / openproject.OPENPROJECT
        op_folder.mkdir(parents=True, exist_ok=True)
        client.sample(op_folder, write_config(self.kept / "op-host.json", [1, 2], [4]), keyring, Stub(), SAMPLED)
        payload = {**self.snapshot()["settings"], "undo": 5, "board": {"lanes": "none"}, "proof": None}
        self.assertEqual(self.post_json("/api/settings", payload, self.guard(self.host))[0], 200)
        details = [{"key": f"github:{REPO}#{number}", "version": "2026-11-29T10:00:00Z", "values": {"body": "Body", "assignees": [], "milestone": None}, "comments": [{"author": "dev", "body": "first", "created": "c"}]} for number in (4, 6)]
        self.httpd.hub.source_details.record(details, time.time())

    def drain(self) -> None:
        """Keeps every queued source job in seen and takes it off the hub,
        as a runner would, so the next width's Save is no second click.
        """
        for job in self.httpd.hub.jobs.listed():
            if job.get("kind") == "source":
                self.seen[job["id"]] = job
        self.httpd.hub.jobs.keep(lambda job: job.get("kind") != "source" or job["id"] not in self.seen)

    def jobs(self) -> list[dict]:
        self.drain()
        return [job["items"][0] for job in sorted(self.seen.values(), key=lambda job: job["created_ts"])]

    def test_edit_create_and_reply_in_the_popup_at_1920_and_390(self):
        local = f"http://localhost:{self.port}/"
        steps = [{"width": width, "height": height, "url": f"{local}?{width}#tasks/board", "probe": probe(EDIT), "shot": str(OUT / f"chromium-{width}-source-edit.png")} for width, height in WIDTHS]
        data = self.drive(steps, self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        (OUT / "chromium-source-edit.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for found, (width, _) in zip(data["results"], WIDTHS, strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertTrue(found["saved"] and found["replied"] and found["created"], found)
                self.assertEqual(found["thread"], ["dev cfirst"])
                self.assertFalse(found["wide"], found)
        saves = [one["changes"] for one in self.jobs() if one["action"] == "edit"]
        self.assertEqual(saves[0], {"title": "Fix OP#124 docs, edited", "labels": ["docs", "ux"]})
        self.assertEqual(sorted({one["action"] for one in self.jobs()}), ["comment", "create", "edit"])

    def test_drag_a_pr_and_a_work_package_and_a_refused_drop_at_1920(self):
        settings = self.snapshot()["settings"]
        payload = {**settings, "openproject": {**settings.get("openproject", {}), "statuses": {"9": "review"}}, "proof": None}
        self.assertEqual(self.post_json("/api/settings", payload, self.guard(self.host))[0], 200)
        steps =[{"width": 1920, "height": 1080, "url": f"http://localhost:{self.port}/?drag#tasks/board", "probe": probe(DRAG), "shot": str(OUT / "chromium-1920-source-drag.png")}]
        data = self.drive(steps, self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertIn("Done means merged or closed", found["refused"])
        drops = [(one["source"], one["changes"], one["not_before"] is not None) for one in self.jobs()]
        self.assertEqual(drops, [("github", {"draft": False}, True), ("openproject", {"status": drops[1][1]["status"]}, True)])

    def test_link_and_unlink_in_the_popup_at_1920_and_390(self):
        local = f"http://localhost:{self.port}/"
        steps = [{"width": width, "height": height, "url": f"{local}?{width}-link#tasks/board", "probe": probe(LINK), "shot": str(OUT / f"chromium-{width}-source-link.png")} for width, height in WIDTHS]
        data = self.drive(steps, self.authenticator(), "cdp.mjs", os.environ.get("CHROMIUM", "chromium"))
        for found, (width, _) in zip(data["results"], WIDTHS, strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertTrue(found["linked"] and found["unlinked"], found)
                self.assertFalse(found["wide"], found)
        self.assertEqual([(one["action"], one["changes"]) for one in self.jobs()][:2], [("link", {"other": {"id": 123, "project": 1}}), ("unlink", {"other": {"id": 123, "project": 1}})])

    def test_words_typed_while_a_reply_goes_out_stay(self):
        given = {"open": {"kind": "source", "id": '#main .gh-board-card[data-github="o/r#6"]'}, "field": "#popup .src-popup .src-reply", "send": '#popup [data-src-action="reply"]', "path": "/api/sources/actions", "words": "Thanks", "more": ", merged soon"}
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?typed#tasks/board", "probe": marks.flow("typed_meanwhile", given), "shot": str(OUT / "chromium-1366-source-reply.png")}
        [found] = self.drive([step], self.authenticator(), init=(marks.PROBES / "held_answers.js").read_text(encoding="utf-8"))["results"]
        self.assertEqual(", merged soon", found.get("left"), found)


if __name__ == "__main__":
    unittest.main()
