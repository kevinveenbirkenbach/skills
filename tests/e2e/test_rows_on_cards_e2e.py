"""Issue 154 in Chromium: a row that needs its Match card opens it before any passkey."""

from __future__ import annotations

import json
import threading
import unittest.mock
from pathlib import Path

import _probe_files
import hub_e2e_kit as base
from hub_support import files_read, runner
from kvb_orchestrator import batches
from test_hub_row_refusals import RowCase
from test_inbox_gone_rows_e2e import HOLD
from test_match_places_e2e import browser_did
from test_undrawn_commit_e2e import needs_chromium


@needs_chromium
class TestRowsOnCards(RowCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def pin(self):
        return self.signer if hasattr(self, "signer") else super().pin()

    def add(self) -> None:
        self.script = Path(self.council) / "ship.sh"
        self.script.write_text("echo shipped\n", encoding="utf-8")
        commands = {"free": "git status", "files": f"bash {self.script}", "merge": f"git merge --no-edit {'a' * 40}"}
        self.write_council({"rasci.json": {f"operator/{name}": {"title": command, "workdir": str(self.council), "description": name, "check": "manual", "status": "queued", "roles": {"Operator": "R", "Skills": "A"}} for name, command in commands.items()}})

    def probed(self, name: str, view: str, init: str | None = None, **args: object) -> dict:
        base.OUT.mkdir(parents=True, exist_ok=True)
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?154#{view}", "probe": _probe_files.filed(name, **args), "shot": str(base.OUT / f"chromium-1366-{name}.png")}
        with unittest.mock.patch.object(batches, "UNDO", 0.3):
            data = self.drive([step], self.authenticator(), init=init)
        self.assertEqual([error for error in data["errors"] if "(style-src-elem)" not in error and "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        return found

    def test_chromium_offers_the_card_of_a_row_that_needs_it_in_every_place_and_run_for_the_other(self):
        failed = {"task": "operator/merge", "command": f"git merge --no-edit {'a' * 40}", "head": "b" * 40, "error": "no such commit", "kind": "merge"}
        self.assertEqual(self.post_json(runner.PREVIEWS, failed, self.client())[0], 200)
        free, held = "operator:operator/free", ["operator:operator/files", "operator:operator/merge"]
        found = self.probed("rows_on_cards", "tasks/operator", free=free, held=held)
        places = ("operator", "home", "stream", "entry")
        self.assertEqual(found["offers"], {place: {free: [False], **{ref: [True] for ref in held}} for place in places}, found)
        self.assertEqual(found["opens"], {f"{place} {ref}": True for place in places for ref in held}, found)
        self.assertIn("Its command names files that only its Match card shows", found["why"])
        self.assertIn("Nothing was signed", found["key"] or "", found)
        self.assertEqual((found["keyOpens"], found["aloneOpens"], found["sheetOpens"]), (True, True, True), found)
        self.assertEqual(found["sheet"], ["Not in this signature, only their Match cards can approve them: 1", "Grant 1", ["git status"]], found)
        self.assertEqual((found["signs"], found["wide"]), ([], False), found)

    def test_chromium_shows_the_refusal_itself_of_a_row_run_before_the_runner_read_its_files(self):
        def run() -> None:
            jobs = self.httpd.hub.jobs
            browser_did(lambda: any(job["status"] == "queued" for job in jobs.listed()))
            self.cycle(runner.time)
            files_read(self)

        self.httpd.hub.merge_previews.remove("operator:operator/files")
        rows = threading.Thread(target=run, daemon=True)
        self.addCleanup(rows.join, 30)
        rows.start()
        found = self.probed("refused_without_card", "tasks/operator", ref="operator:operator/files")
        self.assertIn(f"Not started: {runner.shown_files.UNSEEN.format(repr(str(self.script))).removeprefix('refused: ')}", found["why"], json.dumps(found))

    def test_chromium_says_that_a_row_is_gone_whose_card_the_click_asks_for(self):
        frozen, left = type(self.httpd.hub), json.loads((self.council / "rasci.json").read_text(encoding="utf-8"))
        left.pop("operator/files")
        drawn = frozen.render

        def render(hub: object, nonce: str) -> tuple[str, str]:
            page = drawn(hub, nonce)
            self.write_council({"rasci.json": left})
            return page

        with unittest.mock.patch.object(frozen, "render", render):
            found = self.probed("gone_without_card", "tasks/operator", HOLD, ref="operator:operator/files")
        self.assertEqual((found["label"], found["said"], found["listed"]), ("Run", f"Run: bash {self.script}: already done or removed elsewhere", False), found)


if __name__ == "__main__":
    unittest.main()
