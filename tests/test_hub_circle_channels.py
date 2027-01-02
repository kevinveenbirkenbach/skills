from __future__ import annotations

import contextlib
import io
import json
import shutil
import subprocess
import time
import unittest

import _mail_stub
from _channels_case import (
    ALICE,
    CAROL,
    ME,
    ROOMS,
    TEAM_ROOM,
    WORDS,
    ChannelsCase,
    channelitems,
)
from hub_support import REPO_ROOT, hostkey
from kvb_orchestrator import channelbook, handler, threads

ALL = ["radio", "matrix", "mail"]
PEOPLE = {"p1": {"name": "Alice", "identities": [{"kind": "matrix", "value": ALICE}, {"kind": "radio", "value": "ada"}]},
          "p2": {"name": "Carol", "identities": [{"kind": "email", "value": "carol@example.org"}]}}
CIRCLES = {"team": {"agents": ["Ada", "Bo"], "people": ["p1"], "circles": ["inner"]}, "inner": {"agents": ["ada", "Cy"], "people": ["p1", "p2"], "circles": []}, "other": {"agents": ["Di"], "people": [], "circles": []}}


class TestReach(unittest.TestCase):
    def test_everyone_in_the_circles_and_their_subcircles_is_reached_once_and_nobody_else(self):
        found = channelbook.reach(CIRCLES, ["team", "inner"], PEOPLE, str.casefold)
        self.assertEqual([(member.name, sorted(member.ends)) for member in found], [("Ada", ["radio"]), ("Bo", ["radio"]), ("Cy", ["radio"]), ("Alice", ["matrix"]), ("Carol", ["mail"])])

    def test_a_person_with_a_radio_name_of_their_own_is_called_by_it(self):
        found = channelbook.reach({"one": {"agents": [], "people": ["p1"], "circles": []}}, ["one"], PEOPLE, str.casefold)
        self.assertEqual(found[0].ends, {"radio": "ada", "matrix": ALICE})

    def test_circles_that_hold_each_other_end(self):
        circles = {"one": {"agents": ["Ada"], "people": [], "circles": ["two"]}, "two": {"agents": ["Bo"], "people": [], "circles": ["one"]}}
        self.assertEqual([member.name for member in channelbook.reach(circles, ["one"], {}, str.casefold)], ["Ada", "Bo"])


class TestItems(unittest.TestCase):
    def test_an_item_that_hides_something_or_reaches_further_is_refused(self):
        good = channelitems.mail_item("0" * 16, "a@example.org", "Team", "Hi", (threads.fresh_id(), 0))
        self.assertIsNone(channelitems.problem(good))
        for change in ({"address": "a@example.org, b@example.org"}, {"address": "a@example.org\r\nBcc: b@example.org"}, {"subject": "Team\r\nBcc: b@example.org"}, {"text": " "}, {"text": "a\u202eb"}, {"thread": "thr-1"}, {"place": True}, {"bcc": "b@example.org"}):
            with self.subTest(change=change):
                self.assertIsNotNone(channelitems.problem({**good, **change}))

    def test_a_channel_names_its_ways_in_one_order_and_each_circle_once(self):
        for circles, ways in ((["team"], ["mail", "radio"]), (["team", "team"], ["radio"]), ([], ["radio"]), (["team"], []), (["team"], ["fax"])):
            with self.subTest(circles=circles, ways=ways):
                self.assertIsNotNone(channelitems.problem(channelitems.channel_item("set", "all", "All", circles, ways)))


@unittest.skipUnless(shutil.which("node"), "no node")
class TestWords(unittest.TestCase):
    def test_the_page_names_each_address_it_signs_for_sends_no_recording_and_calls_nothing_sent_that_waits(self):
        done = subprocess.run(["node", str(REPO_ROOT / "tests" / "fixtures" / "circles" / "ways.js"), str(REPO_ROOT / "orchestrator" / "templates" / "channels.js")], capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), {
            "shown": "Reaches Ada (Radio), Alice (Matrix, Mail). No address for Ada (Matrix, Mail), Alice (Radio).",
            "signed": "Reaches Ada (Radio), Alice (Matrix @alice:hs.test, Mail alice@example.org). No address for Ada (Matrix, Mail), Alice (Radio).",
            "nobody": "Reaches nobody.", "refused": [False, False, True, True], "handed": ["handed over", "sent", "stored, the radio did not take all of it"],
        })


class TestChannels(ChannelsCase):
    def peopled(self) -> tuple[str, str]:
        alice = self.person("Alice", ALICE, email="alice@example.org")
        carol = self.person("Carol", CAROL)
        self.circle("inner", "--agent", "Bo", "--person", carol)
        self.circle("team", "--agent", "Ada", "--agent", "Guest Gem", "--person", alice, "--circle", "inner")
        self.circle("other", "--agent", "Di", "--person", alice)
        return alice, carol

    def test_a_circle_serves_an_agent_a_person_an_external_agent_and_a_circle_at_once(self):
        alice, _ = self.peopled()
        found = next(row for row in self.read("/api/circles")["circles"] if row["id"] == "team")
        self.assertEqual({key: found["members"][key] for key in ("agents", "people", "circles")}, {"agents": ["Ada", "Guest Gem"], "people": [alice], "circles": ["inner"]})

    def test_a_channel_is_stored_only_with_the_passkey(self):
        self.peopled()
        item = channelitems.channel_item("set", "all", "All", ["team"], ["radio"])
        for proof in (None, self.forged(item)):
            with self.subTest(proof=proof):
                self.assertEqual(self.route("/api/channels", {"items": [item], "proof": proof})[0], 400)
                self.assertEqual(self.view()["channels"], [])
        self.assertEqual(self.channel("all", ["team"], ["radio"])[0], 200)
        found = self.view()["channels"][0]
        self.assertEqual((found["id"], found["circles"], found["transports"]), ("all", ["team"], ["radio"]))
        self.assertEqual([member["name"] for member in found["reach"]], ["Ada", "Bo", "Guest Gem", "Alice", "Carol"])
        self.assertEqual(self.changed(channelitems.channel_item("drop", "all", "All", [], []))[0], 200)
        self.assertEqual(self.view()["channels"], [])

    def test_a_circle_stays_while_a_channel_reaches_it_and_an_edit_keeps_the_channel(self):
        self.peopled()
        self.channel("all", ["other"], ["radio"])
        drop = [{"kind": "notes", "argv": ["drop", "other"]}]
        status, found = self.signed("/api/sign", "/api/notes", {"items": drop})
        self.assertEqual(status, 400)
        self.assertIn("the channel All reaches circle other", found["text"])
        self.circle("other", "--agent", "Ed")
        self.assertEqual([member["name"] for member in self.view()["channels"][0]["reach"]], ["Ed"])
        self.channel("all", ["team"], ["radio"])
        self.assertEqual(self.signed("/api/sign", "/api/notes", {"items": drop})[0], 200)

    def test_a_channel_of_a_circle_that_is_not_there_is_refused(self):
        self.assertEqual(self.channel("all", ["nowhere"], ["radio"])[0], 400)

    def test_one_message_reaches_each_member_once_per_way_and_names_who_cannot_be_reached(self):
        self.peopled()
        self.channel("all", ["team", "other"], ALL)
        self.matrix_runs()
        self.mail_runs()
        thread = threads.fresh_id()
        status, found = self.said("all", thread)
        self.assertEqual(status, 200, found)
        self.assertEqual((found["sent"], found["ok"]), (4 + 2 + 1, True))
        self.assertEqual({(row["name"], row["transport"]) for row in found["unreached"]},
                         {("Alice", "radio"), ("Carol", "radio"), ("Carol", "mail"), *((name, way) for name in ("Ada", "Bo", "Di", "Guest Gem") for way in ("matrix", "mail"))})
        rows = [row for row in self.news() if WORDS in row["text"]]
        self.assertEqual(sorted(row["to"][0] for row in rows), ["Ada", "Bo", "Di", "Guest Gem"])
        self.assertEqual({row["thread"] for row in rows}, {thread})
        self.matrix_runs()
        self.mail_runs()
        self.assertEqual(sorted((room, content["body"], content["world.veen.thread"]) for room, content in self.homeserver.posted()), [(ROOMS[ALICE], WORDS, thread), (ROOMS[CAROL], WORDS, thread)])
        self.assertEqual([to for to, _ in self.box.sent], ["alice@example.org"])

    def test_a_message_signed_for_one_text_or_channel_sends_no_other(self):
        self.peopled()
        self.channel("all", ["team"], ["radio"])
        self.channel("few", ["other"], ["radio"])
        fields = {"channel": "few", "class": "post", "text": WORDS, "thread": threads.fresh_id()}
        proof = self.signer.proof(self.route("/api/channels/message/sign", fields)[1]["payload"], self.origin)
        for change in ({"channel": "all"}, {"text": "Delete everything"}, {"class": "call"}):
            with self.subTest(change=change):
                self.assertEqual(self.route("/api/channels/message", {**fields, **change, "proof": proof})[0], 400)
        self.assertEqual(self.route("/api/channels/message", {**fields, "proof": None})[0], 400)
        self.assertEqual(self.news(), [])
        self.assertEqual(self.route("/api/channels/message", {**fields, "proof": proof})[0], 200)
        self.assertEqual(self.route("/api/channels/message", {**fields, "proof": proof})[0], 400)
        self.assertEqual(len(self.news()), 1)

    def test_a_way_that_is_not_set_up_refuses_the_message_before_it_is_signed(self):
        self.peopled()
        self.channel("all", ["team"], ALL)
        status, found = self.said("all", threads.fresh_id())
        self.assertEqual(status, 400)
        self.assertIn("Mail is not set up", found["text"])
        self.httpd.hub.status_file().unlink()
        for status, found in (self.said("all", threads.fresh_id()), self.changed(channelitems.source_item("team", "matrix", TEAM_ROOM))):
            self.assertEqual(status, 400)
            self.assertIn("Matrix is not set up", found["text"])

    def test_a_circle_mirrors_the_members_of_a_room_and_who_leaves_is_gone(self):
        alice, _ = self.peopled()
        self.circle("room")
        self.assertEqual(self.changed(channelitems.source_item("room", "matrix", TEAM_ROOM))[0], 200)
        self.channel("all", ["room"], ["matrix"])
        self.homeserver.joined = {ALICE: "Alice", "@zed:hs.test": "Zed"}
        self.matrix_runs()
        source = self.view()["sources"][0]
        self.assertEqual([(row["name"], row["person"]) for row in source["members"]], [("Alice", alice), ("Zed", "")])
        self.assertEqual([member["name"] for member in self.view()["channels"][0]["reach"]], ["Alice"])
        self.homeserver.joined = {"@zed:hs.test": "Zed"}
        self.matrix_runs()
        self.assertEqual([row["name"] for row in self.view()["sources"][0]["members"]], ["Zed"])
        self.assertEqual(self.view()["channels"][0]["reach"], [])
        self.changed(channelitems.channel_item("drop", "all", "All", [], []))
        drop = {"items": [{"kind": "notes", "argv": ["drop", "room"]}]}
        status, found = self.signed("/api/sign", "/api/notes", drop)
        self.assertEqual((status, "mirrors a group" in found["text"]), (400, True))
        self.changed(channelitems.source_item("room", "", ""))
        self.assertEqual(self.view()["sources"], [])
        self.assertEqual(self.signed("/api/sign", "/api/notes", drop)[0], 200)

    def asked(self) -> int:
        """Returns:
            How often the homeserver was asked who is in TEAM_ROOM.
        """
        return sum("joined_members" in call[1] for call in self.homeserver.calls)

    def test_a_mapping_is_checked_once_and_its_room_read_until_it_ends(self):
        self.circle("room")
        item = channelitems.source_item("room", "matrix", TEAM_ROOM)
        self.changed(item)
        self.matrix_runs()
        self.matrix_runs()
        self.assertEqual(self.asked(), 2)
        row = self.httpd.hub.channel_book.mapped("matrix")[0]
        self.changed(channelitems.source_item("room", "", ""))
        self.matrix_runs()
        self.httpd.hub.channel_book.take([row["item"]], row["proof"], time.time())
        self.matrix_runs()
        self.assertEqual(self.asked(), 2, "a mapping that ended comes back with a new signature only")
        self.assertIn("map the circle again", self.view()["sources"][0]["problem"])

    def test_a_room_the_host_cannot_read_says_why_until_it_can(self):
        self.circle("room")
        self.changed(channelitems.source_item("room", "matrix", TEAM_ROOM))
        self.homeserver.joined = {"@zed:hs.test": "Zed"}
        self.matrix_runs()
        self.assertEqual(self.view()["sources"][0]["problem"], "")
        self.homeserver.joined = None
        self.matrix_runs()
        source = self.view()["sources"][0]
        self.assertEqual([row["name"] for row in source["members"]], ["Zed"])
        self.assertIn("HTTP 403 M_FORBIDDEN; invite the Matrix account", source["problem"])
        self.homeserver.broken = {"/joined_members": (502, {})}
        self.matrix_runs()
        self.assertIn("the laptop tries again", self.view()["sources"][0]["problem"])
        self.assertNotIn("invite", self.view()["sources"][0]["problem"])
        self.homeserver.broken = {}
        self.homeserver.joined = {}
        self.matrix_runs()
        self.assertEqual((self.view()["sources"][0]["problem"], self.view()["sources"][0]["members"]), ("", []))

    def test_the_names_of_a_room_go_with_the_last_circle_that_mirrors_it(self):
        for circle in ("one", "two"):
            self.circle(circle)
            self.changed(channelitems.source_item(circle, "matrix", TEAM_ROOM))
        self.homeserver.joined = {"@zed:hs.test": "Zed"}
        self.matrix_runs()
        file = self.httpd.hub.channel_book.file
        self.changed(channelitems.source_item("one", "", ""))
        self.assertEqual([row["name"] for row in self.view()["sources"][0]["members"]], ["Zed"])
        self.assertIn(b"@zed:hs.test", file.read_bytes())
        self.changed(channelitems.source_item("two", "", ""))
        self.assertNotIn(b"@zed:hs.test", file.read_bytes())

    def test_the_host_reads_no_room_the_operator_did_not_sign_for(self):
        self.circle("room")
        item = channelitems.source_item("room", "matrix", TEAM_ROOM)
        for written, proof in ((item, self.forged(item)), (item, {}), ({"room": TEAM_ROOM}, {})):
            with self.subTest(written=written, proof=proof):
                self.httpd.hub.channel_book.take([{**item, **written}], proof, time.time())
                with contextlib.redirect_stderr(io.StringIO()):
                    self.matrix_runs()
                self.assertEqual(self.asked(), 0)
                self.assertEqual(self.view()["sources"][0]["members"], [])

    def test_a_circle_mirrors_a_group_of_openproject_as_its_host_client_wrote_it(self):
        alice = self.person("Alice", ALICE, openproject="5")
        self.circle("group")
        self.changed(channelitems.source_item("group", "openproject", "9"))
        file = self.kept / "openproject" / "openproject.json"
        file.parent.mkdir()
        file.write_text(json.dumps({"groups": [{"id": 9, "name": "Infra", "members": [{"id": 5, "name": "Alice"}, {"id": 6, "name": "Zed"}]}]}), encoding="utf-8")
        found = self.view()
        self.assertEqual([(row["name"], row["person"]) for row in found["sources"][0]["members"]], [("Alice", alice), ("Zed", "")])
        self.assertEqual((found["groups"], found["sources"][0]["problem"]), ([{"id": "9", "name": "Infra"}], ""))

    def test_a_group_the_host_cannot_read_says_why_and_what_ends_that(self):
        self.circle("group")
        self.changed(channelitems.source_item("group", "openproject", "9"))
        self.assertEqual(self.view()["sources"][0]["problem"], "", "nobody looked yet")
        file = self.kept / "openproject" / "openproject.json"
        file.parent.mkdir()
        for written, words in (({"groups": []}, "stop mirroring"), ({"groups": [], "groups_error": "HTTP 403"}, "(HTTP 403); let that user see them"), ({"groups": [], "error": "HTTP 502"}, "(HTTP 502); the laptop tries again")):
            with self.subTest(written=written):
                file.write_text(json.dumps(written), encoding="utf-8")
                self.assertIn(words, self.view()["sources"][0]["problem"])

    def test_no_route_of_the_hub_changes_who_is_in_a_room_or_a_group(self):
        routes = [*handler.CHANNEL_ACTIONS, *handler.HUMAN_ACTIONS]
        self.circle("room")
        self.changed(channelitems.source_item("room", "matrix", TEAM_ROOM))
        self.matrix_runs()
        written = [(method, url) for method, url, _, _ in self.homeserver.calls if method != "GET"]
        self.assertEqual(written, [])
        self.assertEqual([route for route in routes if "member" in route or "invite" in route], [])

    def test_the_password_of_the_mail_server_reaches_neither_the_hub_nor_a_page(self):
        self.peopled()
        self.channel("all", ["team"], ALL)
        self.matrix_runs()
        self.mail_runs()
        self.said("all", threads.fresh_id())
        self.mail_runs()
        self.assertTrue(self.box.sent)
        leaked = [path for path in self.state.rglob("*") if path.is_file() and _mail_stub.PASSWORD.encode() in path.read_bytes()]
        self.assertEqual(leaked, [])
        for path in ("/api/state", "/api/channels", "/api/settings"):
            self.assertNotIn(_mail_stub.PASSWORD, self.get(path)[2].decode())

    def test_the_host_routes_need_the_paired_key(self):
        for path, payload in (("/api/mail/status", {"ready": True, "reason": ""}), ("/api/mail/replies", {"replies": []}), ("/api/matrix/receipts", {"receipts": []}), ("/api/matrix/members", {"room": TEAM_ROOM, "members": [{"member": ME, "name": "me"}]})):
            with self.subTest(path=path):
                self.assertIn(self.post_json(path, payload, self.guard(self.host))[0], (401, 403))
                self.assertIn(self.post_json(path, payload, {"Host": self.host, "X-Kvb-Orchestrator": "1"})[0], (401, 403))

    def test_the_addresses_of_people_and_the_waiting_messages_are_for_the_paired_key_only(self):
        for jobs in ("/api/mail/jobs", "/api/matrix/jobs"):
            with self.subTest(jobs=jobs):
                self.assertEqual(self.call("GET", jobs, None, self.client())[0], 403)
                self.assertEqual([self.host_call(pair, "GET", jobs)[0] for pair in (hostkey.generated(), self.pair)], [403, 200])


if __name__ == "__main__":
    unittest.main()
