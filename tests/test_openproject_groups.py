from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path

from _channels_case import channelitems
from kvb_orchestrator import channelbook, projectgroups
from kvb_orchestrator.people import PEOPLE_DB
from openproject_support import BASE, Stub, client, hal, keyring, write_config

NOW = 1_800_000_000
INFRA = {"_type": "Group", "id": 9, "name": "Infra", "_links": {"members": [{"href": "/api/v3/users/5", "title": "Ada"}, {"href": None, "title": "Hidden"}, {"title": "No link"}, "odd"]}}
OTHER = {"_type": "Group", "id": 10, "name": "Other", "_links": {"members": [{"href": "/api/v3/users/6", "title": "Zed"}]}}
BARE = {"id": 9, "name": "Infra"}
WHOLE = {**BARE, "members": [{"id": 5, "name": "Ada"}]}


class GroupsCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)


class TestGroups(GroupsCase):
    def sampled(self, stub: Stub, groups: list | None, wanted: set[int], url: str) -> dict:
        """Args:
            wanted: the groups a circle mirrors.
        """
        if groups is not None:
            stub.routes["/groups"] = hal(groups)
        host = client.host_config(write_config(self.folder / "host.json", [1], [], url=url))
        return client.sampled(self.folder, (*host, client.Mirrored(frozenset(wanted), "")), lambda _: keyring(BASE), stub, NOW)

    def test_a_group_keeps_its_members_that_name_a_user(self):
        found = self.sampled(Stub(), [INFRA, {"_type": "Group", "id": 10, "name": "Empty"}, {"id": "x", "name": "odd"}], {9, 10}, BASE)
        self.assertEqual(found["groups"], [WHOLE, {"id": 10, "name": "Empty", "members": []}])

    def test_a_refused_list_says_why_and_keeps_the_last_one_of_this_instance_and_none_of_another(self):
        self.sampled(Stub(), [INFRA], {9}, BASE)
        refused = self.sampled(Stub(failing=("/groups",)), None, {9}, BASE)
        self.assertEqual((refused["groups"], "500" in refused["groups_error"], refused["error"]), ([WHOLE], True, ""))
        self.assertEqual(self.sampled(Stub(down=True), None, {9}, BASE)["groups"], [WHOLE])
        self.assertEqual(self.sampled(Stub(failing=("/groups",)), None, {9}, "https://other.example.org")["groups"], [])

    def test_only_a_group_a_circle_mirrors_has_members(self):
        found = self.sampled(Stub(), [INFRA, OTHER], {9}, BASE)
        self.assertEqual(found["groups"], [WHOLE, {"id": 10, "name": "Other"}])

    def test_the_members_go_with_the_last_circle_also_while_nobody_answers(self):
        for stub in (Stub(down=True), Stub(failing=("/groups",))):
            with self.subTest(down=stub.down):
                self.sampled(Stub(), [INFRA], {9}, BASE)
                self.sampled(stub, None, set(), BASE)
                self.assertEqual(json.loads((self.folder / client.OUTPUT).read_text(encoding="utf-8"))["groups"], [BARE])

    def test_only_reads_go_out(self):
        stub = Stub()
        self.sampled(stub, [INFRA], {9}, BASE)
        self.assertEqual({method for method, *_ in stub.calls}, {"GET"})


class TestMirrored(GroupsCase):
    def test_the_laptop_reads_which_groups_the_circles_mirror_now(self):
        self.assertEqual(client.mirrored(self.folder), (frozenset(), ""))
        book = channelbook.ChannelBook(self.folder / PEOPLE_DB)
        for (circle, source, target), wanted in ((("one", "openproject", "9"), {9}), (("two", "openproject", "9"), {9}), (("room", "matrix", "!team:hs.test"), {9}), (("one", "", ""), {9}), (("two", "", ""), set())):
            with self.subTest(circle=circle, source=source):
                book.take([channelitems.source_item(circle, source, target)], {}, time.time())
                self.assertEqual(client.mirrored(self.folder), (wanted, ""))

    def test_the_members_stay_and_the_page_hears_why_while_nobody_can_read_the_circles(self):
        out, stub = self.folder / "openproject", Stub()
        out.mkdir()
        stub.routes["/groups"] = hal([INFRA, OTHER])
        config = write_config(self.folder / "host.json", [1], [], url=BASE)
        channelbook.ChannelBook(self.folder / PEOPLE_DB).take([channelitems.source_item("one", "openproject", "9")], {}, time.time())
        for unread in (False, True):
            with self.subTest(unread=unread):
                if unread:
                    (self.folder / PEOPLE_DB).write_bytes(b"no database")
                client.every(out, (config, self.folder), lambda _: keyring(BASE), stub, NOW)
                found = projectgroups.project_groups(out)
                self.assertEqual((found.members("9"), found.members("10")), ([{"member": "5", "name": "Ada"}], []))
                self.assertEqual("which groups the circles mirror" in found.problem_of("9"), unread, found.problem_of("9"))


if __name__ == "__main__":
    unittest.main()
