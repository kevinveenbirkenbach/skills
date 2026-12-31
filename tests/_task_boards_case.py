from __future__ import annotations

import json
import time

from hub_case import HubCase

URL = "https://op.example.org"
TASKS = {
    "work/big": {"title": "Mail costs no turn", "worker": "Rocky", "status": "running", "roles": {"Rocky": "RA"}, "key_results": [{"text": "x", "met": False}]},
    "work/held": {"title": "A task whose agent has no circle", "worker": "Vera", "status": "running", "roles": {}},
}
BOOK = {
    "work/big": {"id": 501, "url": f"{URL}/work_packages/501", "project": 5, "reason": "", "person": {"due": "2027-01-10", "priority": "High"}},
    "work/held": {"reason": "Vera belongs to no circle"},
}


class TaskBoardsCase(HubCase):
    def setUp(self) -> None:
        super().setUp()
        self.write_council({"rasci.json": TASKS})
        folder = self.kept / "openproject"
        folder.mkdir(parents=True, exist_ok=True)
        projects = [{"id": 5, "identifier": "hub", "name": "Hub"}, {"id": 6, "identifier": "store", "name": "Store and interface"}]
        (folder / "openproject.json").write_text(json.dumps({"version": 1, "t": int(time.time()), "checked": int(time.time()), "url": URL, "config": {"projects": [5], "boards": []}, "discovered": {"projects": projects, "boards": []},
                                                             "statuses": [{"id": 1, "name": "New", "closed": False, "default": True, "position": 1}]}), encoding="utf-8")
        (folder / "tasks.json").write_text(json.dumps({"version": 1, "error": "the agents have no user of their own yet: run secret-tool store", "tasks": BOOK}), encoding="utf-8")
        with self.httpd.hub.circle_book.transaction() as db:
            for circle, name in (("core-tests", "Core and tests"), ("store-interface", "Store and interface")):
                self.httpd.hub.circle_book.write(db, {"argv": ["circle", circle, "--name", name]}, "{}", 0)
