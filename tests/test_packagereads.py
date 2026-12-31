from __future__ import annotations

import tempfile
import unittest
import unittest.mock
from pathlib import Path

from openproject_support import (
    API,
    PULLS,
    Stub,
    client,
    hal,
    halclient,
    keyring,
    wp,
    write_config,
)

NOW = 1_800_000_000
STEP = 300
PULL_LINK = "github_pull_requests"


def offering(ident: int) -> dict:
    return wp(ident, f"Item {ident}", (1, "New"), _links={PULL_LINK: {"href": f"{API}/work_packages/{ident}/{PULL_LINK}"}})


class TestTurns(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.folder = Path(held.name)
        self.clock = [0.0]
        self.stub = Stub()

    def run_at(self, now: int, ids: list[int], cost: str) -> dict:
        """Args:
            cost: the end of the paths whose request takes the whole time the sources have.
        """
        self.clock[0] = 0.0

        def send(method, url, headers, body):
            if url.split("?")[0].endswith(cost):
                self.clock[0] += client.SOURCES_SECONDS
            return self.stub(method, url, headers, body)

        with unittest.mock.patch.object(halclient.time, "monotonic", lambda: self.clock[0]), unittest.mock.patch.object(client.packagereads, "READERS", 1):
            return client.sample(self.folder, write_config(self.folder / "host.json", ids, []), keyring, send, now)

    def test_two_runs_a_deadline_cuts_refresh_different_sources_and_still_read_the_schemas(self):
        self.stub.routes["/projects/3/versions"] = hal([])
        fresh = []
        for turn in range(3):
            now = NOW + turn * STEP
            found = self.run_at(now, [1, 2, 3], "/versions")
            fresh.append([entry["id"] for entry in found["sources"] if entry["t"] == now])
            self.assertEqual([entry["id"] for entry in found["sources"]], ["project:1", "project:2", "project:3"])
            self.assertIn("customField3", found["schema"])
            self.assertEqual([user["name"] for user in found["users"]], ["Ada Lovelace"])
        self.assertEqual(fresh, [["project:1"], ["project:2"], ["project:3"]])

    def test_a_work_package_past_the_limit_keeps_its_pull_requests_and_is_asked_in_the_next_run(self):
        idents = [1001, 1002, 1003]
        with unittest.mock.patch.dict(self.stub.routes, {f"/work_packages/{ident}/{PULL_LINK}": hal(PULLS) for ident in idents}), unittest.mock.patch("openproject_support.OPEN_WPS", [offering(ident) for ident in idents]):
            whole = self.run_at(NOW, [1], "/none")
            self.assertEqual([len(item["github"]) for item in whole["work_packages"] if item["id"] in idents], [1, 1, 1])
            asked = []
            with unittest.mock.patch.object(client.packagereads, "LINKS_LIMIT", 2):
                for turn in (1, 2):
                    self.stub.calls.clear()
                    found = self.run_at(NOW + turn * STEP, [1], "/none")
                    self.assertEqual([len(item["github"]) for item in found["work_packages"] if item["id"] in idents], [1, 1, 1])
                    asked.append([int(path.split("/")[2]) for _, path, _, _ in self.stub.calls if path.endswith(PULL_LINK)])
        self.assertEqual(asked, [[1001, 1002], [1003, 1001]])

    def test_a_schema_past_the_limit_is_read_in_the_next_run(self):
        self.stub.routes["/work_packages/schemas/2-1"] = {"_type": "Schema", "customField9": {"type": "String", "name": "Region"}}
        with unittest.mock.patch.object(client.packagereads, "SCHEMAS_LIMIT", 1):
            first, second = (self.run_at(NOW + turn * STEP, [1, 2], "/none")["schema"] for turn in (0, 1))
        self.assertNotIn("customField9", first)
        self.assertEqual({"customField3", "customField9"} & set(second), {"customField3", "customField9"})

    def test_a_field_two_projects_share_leaves_although_the_source_of_one_keeps_failing(self):
        shared = {"type": "String", "name": "Region"}
        with unittest.mock.patch.dict(self.stub.routes, {f"/work_packages/schemas/{ident}-1": {"_type": "Schema", "customField9": shared} for ident in (1, 2)}):
            self.assertIn("customField9", self.run_at(NOW, [1, 2], "/none")["schema"])
        self.stub.failing = ("/projects/2/work_packages",)
        with unittest.mock.patch.dict(self.stub.routes, {f"/work_packages/schemas/{ident}-1": {"_type": "Schema", "customField8": shared} for ident in (1, 2)}):
            self.assertEqual(sorted(self.run_at(NOW + STEP, [1, 2], "/none")["schema"]), ["customField8"])

    def test_the_first_run_after_a_version_without_the_reads_of_a_schema_keeps_what_it_cannot_read(self):
        self.stub.routes["/work_packages/schemas/2-1"] = {"_type": "Schema", "customField9": {"type": "String", "name": "Region"}}
        self.run_at(NOW, [1, 2], "/none")
        written = client.last_run(self.folder)
        del written["schema_reads"]
        client.written(self.folder, written)
        self.stub.failing = ("/work_packages/schemas/2-1",)
        self.assertIn("customField9", self.run_at(NOW + STEP, [1, 2], "/none")["schema"])

    def test_the_time_of_the_sources_starts_after_the_projects_and_boards_were_listed(self):
        found = self.run_at(NOW, [1], "/statuses")
        self.assertEqual([(entry["t"], entry["error"]) for entry in found["sources"]], [(NOW, "")])

    def test_a_kept_item_whose_schema_no_run_has_read_gets_it(self):
        self.run_at(NOW, [1, 2], "/none")
        written = client.last_run(self.folder)
        del written["schema_reads"]
        client.written(self.folder, written)
        self.stub.failing = ("/projects/2/work_packages",)
        found = self.run_at(NOW + STEP, [1, 2], "/none")
        self.assertEqual(sorted(found["schema_reads"]), ["1-1", "2-1"])
        self.assertIn("Critical", found["schema"]["customField3"]["values"])


if __name__ == "__main__":
    unittest.main()
