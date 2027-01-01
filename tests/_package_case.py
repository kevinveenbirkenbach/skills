from __future__ import annotations

import json
import shutil
import time
import unittest.mock
from pathlib import Path

from cloud_order_case import OrderCase
from kvb_orchestrator import batches
from kvb_orchestrator.github import GITHUB
from kvb_orchestrator.packages import ANSWERS_FILE, MERGED_FILE, SHELF_FILE, TEXT_FOLDER

SETTINGS = Path("skills/kvb-org-parallel/scripts/package_settings.py")
OWNER = "Skills"
ORDER = "a" * 16
TESTS = {"passed": 9, "failed": 2, "failed_before": 1, "skipped": 0}
TEXTS = {"handover": "# Done\nThe login.", "questions": [{"title": "Which colour has the button?", "text": "I took blue."}], "files": [{"path": "src/login.py", "added": 2, "removed": 1}], "patch": "+new\n", "more": []}


def mark_of(topic: str, version: int) -> str:
    return f"{abs(hash((topic, version))):064x}"[-64:]


def shelf_row(topic: str, **changes: object) -> dict:
    """Returns:
        The row of the shelf the host writes for a package.
    """
    version = {"version": 1, **changes}["version"]
    return {
        "fingerprint": mark_of(topic, version), "order": ORDER, "version": version, "state": "ready", "finished": True, "at": time.time() - 60, "file": f"/council/private/packages/{topic}-{version}.zip", "owner": OWNER,
        "repository": "o/r", "branch": f"feature/{topic}", "tests": TESTS, "checks": {"static": "passed", "quality": "not run"}, "e2e": "line", "private": False, "held": [], "lifted": False, **changes,
    }


def lay_shelf(kept: Path, packages: dict[str, dict], refused: list[dict]) -> None:
    """Args:
        kept: the hub's kept directory.
        packages: the rows of the shelf, by topic.
        refused: the files the host did not take.
    """
    (kept / GITHUB).mkdir(parents=True, exist_ok=True)
    (kept / GITHUB / SHELF_FILE).write_text(json.dumps({"v": 1, "at": time.time(), "error": "", "packages": packages, "refused": refused}), encoding="utf-8")


class PackageCase(OrderCase):
    """A hub whose host laid packages on the shelf."""

    def setUp(self):
        super().setUp()
        shutil.copy(Path(__file__).resolve().parents[1] / SETTINGS, self.state.parent / SETTINGS)
        self.shelf: dict[str, dict] = {}
        self.refused: list[dict] = []

    def lay(self, topic: str, texts: dict, **changes: object) -> dict:
        """Returns:
            The row of the shelf the host writes for a package with these texts.
        """
        row = shelf_row(topic, **changes)
        self.shelf[topic] = row
        folder = self.kept / GITHUB
        (folder / TEXT_FOLDER).mkdir(parents=True, exist_ok=True)
        (folder / TEXT_FOLDER / f"{topic}.json").write_text(json.dumps({**TEXTS, **texts}), encoding="utf-8")
        self.write_shelf()
        return row

    def sets(self, **levels: dict) -> None:
        """The hub keeps these levels of the packages."""
        kept = self.httpd.hub.settings.get()
        self.httpd.hub.settings.put({**kept, "routing": {**kept["routing"], "cloud": {**kept["routing"]["cloud"], "packages": levels}}}, kept)

    def write_shelf(self) -> None:
        lay_shelf(self.kept, self.shelf, self.refused)

    def host_says(self, answers: dict[str, dict], merged: dict[str, str]) -> None:
        for name, found in ((ANSWERS_FILE, {"answers": answers}), (MERGED_FILE, {"merged": merged})):
            (self.kept / GITHUB / name).write_text(json.dumps({"v": 1, **found}), encoding="utf-8")

    def page(self) -> dict:
        status, _, body = self.get("/api/packages")
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def row(self, topic: str) -> dict:
        return next(row for row in self.page()["packages"] if row["topic"] == topic)

    def called(self, tool: str, arguments: dict, caller: str) -> dict:
        """Returns:
            What the tool answers caller, a refused call as {"error": why}.
        """
        result = self.tool(tool, arguments, caller)
        return {"error": result["content"][0]["text"]} if result["isError"] else result["structuredContent"]

    def answer(self, text: str, **changes: str) -> dict:
        question = {"question": TEXTS["questions"][0]["title"], "caller": OWNER, "topic": "walle-tv", **changes}
        return self.called("cloud_answer", {"topic": question["topic"], "question": question["question"], "text": text}, question["caller"])

    def cards(self) -> list[dict]:
        return [item for item in self.snapshot()["inbox"] if item["kind"] == "decision"]

    def click(self, card: dict, label: str) -> None:
        """The operator answers card with a signature."""
        entry = self.entry("decision", card["id"], label, "")
        with unittest.mock.patch.object(batches, "UNDO", 0.05):
            self.assertEqual(self.approve([entry], self.signed([entry], self.signer))[0], 202)
            self.settle(lambda: self.httpd.hub.decisions.get(card["id"])["status"] == "decided")
            self.drained()

    def post(self, path: str, payload: dict) -> tuple[int, dict | str]:
        status, _, body = self.post_json(path, payload, self.guard(self.host))
        return status, json.loads(body) if body.startswith(b"{") else body.decode("utf-8")
