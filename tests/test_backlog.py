from __future__ import annotations

import json
import zipfile
from unittest import mock

from _backlog_case import (
    FORK,
    HALF_HOUR,
    NOW,
    SECRET,
    SHOP,
    BacklogCase,
    backlog,
    documents,
    issue,
    requirement,
    sampler,
    unittest,
)

SMALL = "🟢 patch"
DAY = 86400


class TestGroups(BacklogCase):
    def test_each_kind_of_point_has_its_group_and_the_groups_stand_in_the_order_of_the_queue(self):
        self.github.add(SHOP, {"001-a.md": requirement(1, 4, 5), "002-b.md": requirement(2, 79, 100), "003-c.md": requirement(3, 0, 4), "004-d.md": requirement(4, 4, 4), "README.md": "# Wishes\n"})
        self.issues = [issue(12, 3, []), issue(11, 9, [])]
        self.package("reader", "done", "# Faster start\n")
        found = self.look(NOW)
        self.assertEqual([(point["id"], point["group"]) for point in found["points"]], [
            (f"package:{SHOP}:reader", "reader"), (f"issue:{SHOP}:11", "issue"), (f"issue:{SHOP}:12", "issue"),
            (f"document:{SHOP}:001-a", "nearly"), (f"document:{SHOP}:002-b", "begun"), (f"document:{SHOP}:003-c", "fresh"),
        ])

    def test_a_document_at_exactly_eighty_percent_is_nearly_done(self):
        self.assertEqual([backlog.group_of(*counts) for counts in ((8, 10), (79, 100), (80, 100), (1, 1), (0, 0), (0, 3), (1, 3))], ["nearly", "begun", "nearly", "", "fresh", "fresh", "begun"])

    def test_a_point_carries_what_its_card_shows(self):
        self.github.add(SHOP, {"497-the-board.md": requirement(497, 2, 3)})
        self.issues = [issue(12, 2, [SMALL], title="fix(cart): the sum is wrong")]
        first, second = self.look(NOW)["points"]
        self.assertEqual((first["area"], first["repo"], first["number"], first["title"], first["url"], first["small"], first["private"]), ("cart", SHOP, 12, "fix(cart): the sum is wrong", f"https://github.com/{SHOP}/issues/12", True, False))
        self.assertEqual((second["area"], second["number"], second["title"], second["ticked"], second["boxes"], second["url"]), ("shop", 497, "Wish 497", 2, 3, f"https://github.com/{SHOP}/blob/HEAD/docs/requirements/497-the-board.md"))

    def test_the_area_of_a_label_goes_before_the_one_of_a_title(self):
        self.assertEqual(backlog.area_of(SHOP, "fix(cart): sum", ["bug", "area: hub"]), "hub")

    def test_an_issue_with_an_open_pull_request_is_no_point_and_a_fork_brings_no_documents(self):
        self.github.add(SHOP, {})
        self.github.add(FORK, {"001-a.md": requirement(1, 0, 5)}, fork=True)
        self.issues = [issue(1, 1, [], prs=[{"repo": SHOP, "number": 2, "url": ""}])]
        self.assertEqual(self.look(NOW)["points"], [])

    def test_a_private_repository_marks_its_points_and_one_github_does_not_show_counts_as_private(self):
        self.github.add(SHOP, {"001-a.md": requirement(1, 0, 5)})
        self.github.add(SECRET, {"001-a.md": requirement(1, 0, 5)}, private=True)
        self.issues = [issue(7, 1, [], repo="example/gone")]
        self.assertEqual({point["id"]: point["private"] for point in self.look(NOW)["points"]}, {"issue:example/gone:7": True, f"document:{SHOP}:001-a": False, f"document:{SECRET}:001-a": True})


class TestNamed(BacklogCase):
    def setUp(self) -> None:
        super().setUp()
        self.github.add(SHOP, {"497-the-board.md": requirement(497, 0, 3), "498-the-next.md": requirement(498, 0, 3)})
        self.issues = [issue(12, 2, []), issue(120, 1, [])]
        self.all = [f"issue:{SHOP}:12", f"issue:{SHOP}:120", f"document:{SHOP}:497-the-board", f"document:{SHOP}:498-the-next"]

    def test_a_point_named_in_a_new_brief_is_gone_at_the_next_look(self):
        self.assertEqual(self.ids(self.look(NOW)), self.all)
        self.brief("board", "Build docs/requirements/497, and mend #12.\nNot yours: 498.", SHOP)
        self.assertEqual(self.ids(self.look(NOW + HALF_HOUR)), [self.all[1], self.all[3]])

    def test_a_brief_names_a_document_in_its_requirement_line_and_an_issue_by_its_link(self):
        self.brief("board", f"Requirement: 498\nSee https://github.com/{SHOP}/issues/120", SHOP)
        self.assertEqual(self.ids(self.look(NOW)), [self.all[0], self.all[2]])

    def test_a_number_of_another_repository_takes_nothing_out(self):
        self.brief("other", "Mend #12 and docs/requirements/497.", "example/other")
        self.assertEqual(self.ids(self.look(NOW)), self.all)

    def test_a_brief_whose_agent_is_through_names_nothing_any_more(self):
        self.brief("board", "docs/requirements/497", SHOP)
        for state, gone in (("working", True), ("merged", False), ("closed", False), ("failed", False)):
            with self.subTest(state=state):
                self.lanes = [{"topic": "board", "state": state, "repository": SHOP}]
                self.assertEqual(self.all[2] not in self.ids(self.look(NOW + HALF_HOUR * (1 + len(self.github.asked)))), gone)

    def test_a_point_comes_back_and_stays_when_its_agent_has_left_the_list_of_agents(self):
        self.brief("board", "docs/requirements/497", SHOP, at=NOW - 3 * DAY)
        self.brief("reader", "Read the package cart-1.zip.", SHOP, at=NOW - 3 * DAY)
        self.package("cart", "done", "# Cart\n")
        self.over = {"board": NOW - 2 * DAY, "reader": NOW - 2 * DAY}
        self.assertEqual(self.ids(self.look(NOW)), [f"package:{SHOP}:cart", *self.all])

    def test_a_brief_written_after_its_agent_left_the_list_names_its_points_again(self):
        self.over = {"board": NOW - 2 * DAY}
        self.brief("board", "docs/requirements/497", SHOP, at=NOW - DAY)
        self.assertEqual(self.ids(self.look(NOW)), [self.all[0], self.all[1], self.all[3]])

    def test_of_two_briefs_of_one_topic_the_newer_one_counts(self):
        self.brief("board", "docs/requirements/498", SHOP, turn="round-2", at=NOW - DAY)
        self.brief("board", "docs/requirements/497", SHOP, turn="round-1", at=NOW)
        self.lanes = [{"topic": "board", "state": "working", "repository": SHOP, "start": NOW + 1}]
        self.assertEqual(self.ids(self.look(NOW)), [self.all[0], self.all[1], self.all[3]])

    def test_a_brief_that_waits_for_its_start_counts_beside_the_one_its_agent_works_on(self):
        self.brief("board", "docs/requirements/497", SHOP, turn="round-1", at=NOW - DAY)
        self.brief("board", "docs/requirements/498", SHOP, turn="round-2", at=NOW - 60)
        self.lanes = [{"topic": "board", "state": "working", "repository": SHOP, "start": NOW - DAY + 60, "ended": None}]
        self.assertEqual(self.ids(self.look(NOW)), self.all[:2])

    def test_a_new_brief_counts_while_the_list_still_holds_the_agent_before_it(self):
        self.brief("board", "docs/requirements/497", SHOP, turn="round-1", at=NOW - DAY)
        self.brief("board", "docs/requirements/498", SHOP, turn="round-2", at=NOW - 60)
        for at, (state, ended) in enumerate((("failed", None), ("merged", NOW - 3600))):
            self.lanes = [{"topic": "board", "state": state, "repository": SHOP, "start": NOW - DAY + 60, "ended": ended}]
            with self.subTest(state=state):
                self.assertEqual(self.ids(self.look(NOW + HALF_HOUR * at)), self.all[:3])

    def test_an_order_nobody_can_read_leaves_the_repository_to_the_list_of_agents(self):
        order = self.brief("board", "Mend #12.", SHOP)
        self.lanes = [{"topic": "board", "state": "working", "repository": SHOP}]
        for at, text in enumerate(('{"repository": ', "[]", '{"repository": 7}')):
            order.write_text(text, encoding="utf-8")
            with self.subTest(order=text):
                found = self.look(NOW + HALF_HOUR * at)
                self.assertEqual((found["error"], self.ids(found)), ("", self.all[1:]))

    def test_a_package_names_the_issues_it_closes_and_the_documents_it_changes(self):
        self.package("work", "working", "# A\n\nCloses #12, see also #120.\n", state="working", paths=["docs/requirements/497-the-board.md", "README.md"])
        self.assertEqual(self.ids(self.look(NOW)), [self.all[1], self.all[3]])

    def test_a_package_nobody_can_read_names_what_its_paths_say(self):
        self.package("work", "working", "Closes #12", state="working", paths=["docs/requirements/497-the-board.md"])
        (self.root / "work-1.zip").write_bytes(b"no zip")
        self.assertEqual(self.ids(self.look(NOW)), [self.all[0], self.all[1], self.all[3]])


class TestSecondReader(BacklogCase):
    def setUp(self) -> None:
        super().setUp()
        self.github.add(SHOP, {})

    def test_only_a_finished_package_without_a_passed_reading_waits_for_one(self):
        cases = (("ready", "not run", "done", True), ("proposal", "failed", "handed over", True), ("ready", "passed", "done", False), ("working", "not run", "working", False), ("abandoned", "not run", "done", False), ("ready", "not run", "merged", False))
        for at, (state, lenses, lane, waits) in enumerate(cases):
            self.package(f"topic-{at}", lane, "\n# A title\n", state=state, lenses=lenses)
            with self.subTest(state=state, lenses=lenses, lane=lane):
                self.assertEqual(f"package:{SHOP}:topic-{at}" in self.ids(self.look(NOW + HALF_HOUR * at)), waits)

    def test_a_package_takes_its_repository_from_the_order_where_the_list_names_none(self):
        self.package("cart", "done", "# Cart\n", home="")
        self.package("lost", "done", "# Lost\n", home="")
        self.brief("cart", "Build the cart.", SHOP)
        found = self.look(NOW)
        self.assertEqual((self.ids(found), found["homeless"]), ([f"package:{SHOP}:cart"], 1))

    def test_a_package_whose_own_words_nobody_can_read_waits_for_a_reader(self):
        self.package("cart", "done", "# Cart\n")
        with zipfile.ZipFile(self.root / "cart-1.zip", "w") as held:
            held.writestr("package.json", "{")
        self.assertEqual(self.ids(self.look(NOW)), [f"package:{SHOP}:cart"])

    def test_a_brief_of_another_agent_that_names_the_package_takes_it_out(self):
        self.package("cart", "done", "# Cart\n")
        self.brief("cart", "Build the cart.", SHOP)
        self.assertEqual(self.ids(self.look(NOW)), [f"package:{SHOP}:cart"])
        self.brief("read", "Read the package cart-1.zip of cart.", SHOP)
        self.assertEqual(self.ids(self.look(NOW + HALF_HOUR)), [])


class TestLook(BacklogCase):
    def setUp(self) -> None:
        super().setUp()
        self.github.add(SHOP, {"001-a.md": requirement(1, 1, 5)}, notices=3)
        self.issues = [issue(12, 2, [])]

    def test_a_failing_answer_changes_nothing_but_the_age(self):
        before = self.look(NOW)
        self.issues = []
        self.github.error = "HTTP 502"
        after = self.look(NOW + HALF_HOUR)
        self.assertEqual((after["error"], after["t"], after["checked"]), ("HTTP 502", NOW, NOW + HALF_HOUR))
        self.assertEqual({key: after[key] for key in ("points", "scanners", "failed", "unread")}, {key: before[key] for key in ("points", "scanners", "failed", "unread")})
        self.github.error = ""
        self.assertEqual((self.ids(self.look(NOW + 2 * HALF_HOUR))), [f"document:{SHOP}:001-a"])

    def test_an_answer_with_a_hole_is_a_failing_one_and_a_repository_the_login_may_not_see_is_none(self):
        before = self.look(NOW)
        self.github.repositories["example/gone"] = self.github.repositories.pop(SHOP)
        self.github.errors = [{"message": "Something went wrong"}]
        self.assertEqual(self.look(NOW + HALF_HOUR)["points"], before["points"])
        self.github.errors = [{"message": "not yours", "type": "FORBIDDEN"}]
        self.assertEqual(self.look(NOW + 2 * HALF_HOUR)["error"], "")

    def test_a_file_of_another_form_is_a_failing_look_that_waits_for_the_next_one(self):
        before = self.look(NOW)
        for at, (file, data) in enumerate((("cloud-store.json", {"packages": [1]}), ("cloud-agents.json", {"lanes": [{}]}), ("github.json", {"t": NOW + 3 * HALF_HOUR})), 1):
            self.sampled(NOW + HALF_HOUR * at, "")
            (self.places.out / file).write_text(json.dumps(data), encoding="utf-8")
            with self.subTest(file=file):
                found = self.run_look(NOW + HALF_HOUR * at)
                self.assertEqual((found["points"], found["t"], found["checked"]), (before["points"], NOW, NOW + HALF_HOUR * at))
                self.assertIn("broke off", found["error"])

    def test_a_store_without_packages_has_none(self):
        self.sampled(NOW, "")
        (self.places.out / "cloud-store.json").write_text("{}", encoding="utf-8")
        found = self.run_look(NOW)
        self.assertEqual((found["error"], len(found["points"])), ("", 2))

    def test_a_sample_that_is_too_old_is_a_failing_answer(self):
        self.look(NOW)
        self.sampled(NOW, "bad credentials")
        found = self.run_look(NOW + 3 * HALF_HOUR)
        self.assertEqual((found["t"], len(found["points"])), (NOW, 2))
        self.assertIn("bad credentials", found["error"])

    def test_it_looks_twice_an_hour_only(self):
        self.look(NOW)
        asked = len(self.github.asked)
        self.look(NOW + 600)
        self.assertEqual(len(self.github.asked), asked)
        self.look(NOW + HALF_HOUR - 30)
        self.assertGreater(len(self.github.asked), asked)

    def test_a_document_is_read_once_until_it_changes(self):
        self.look(NOW)
        texts = lambda: sum("text" in body["query"] for body in self.github.asked)
        self.assertEqual(texts(), 1)
        self.look(NOW + HALF_HOUR)
        self.assertEqual(texts(), 1)
        self.github.repositories[SHOP]["files"]["001-a.md"] = requirement(1, 2, 5)
        self.assertEqual(self.look(NOW + 2 * HALF_HOUR)["points"][1]["ticked"], 2)

    def test_documents_past_the_limit_of_one_look_follow_with_the_next(self):
        self.github.add(SHOP, {f"{at:03}-a.md": requirement(at, 0, 1) for at in range(1, 6)})
        with mock.patch.object(documents, "BLOBS", 2), mock.patch.object(documents, "REQUESTS", 2):
            first, second = self.look(NOW), self.look(NOW + HALF_HOUR)
        self.assertEqual([(found["unread"], len(found["points"])) for found in (first, second)], [(1, 5), (0, 6)])

    def test_a_look_that_ends_in_the_middle_keeps_what_it_read(self):
        self.github.add(SHOP, {f"{at:03}-a.md": requirement(at, 0, 1) for at in range(1, 5)})
        graph, left = self.github.graph, [2]

        def breaking(body: dict) -> tuple[dict | None, str]:
            left[0] -= 1
            return graph(body) if left[0] >= 0 else (None, "HTTP 502")

        with mock.patch.object(documents, "BLOBS", 2), mock.patch.object(self.github, "graph", breaking):
            self.assertEqual(self.look(NOW)["error"], "HTTP 502")
        self.assertEqual(len(json.loads((self.places.out / backlog.HELD).read_text(encoding="utf-8"))["documents"]), 2)

    def test_notices_and_failed_runs_are_numbers_only(self):
        self.github.add(SECRET, {}, notices=None)
        self.github.add(FORK, {}, fork=True)
        link = '<https://api.github.com/x?state=open&per_page=1&page=2>; rel="next", <https://api.github.com/x?state=open&per_page=1&page=7045>; rel="last"'
        self.github.pages = {SHOP: (f"HTTP/2.0 200 OK\r\nLink: {link}\r\n\r\n[{{}}]", ""), SECRET: (None, "gh: Advanced Security is off (HTTP 403)")}
        self.ci = {SHOP: {"state": "red"}, SECRET: {"state": "green"}}
        self.pulls = [{"checks": "FAILURE"}, {"checks": "SUCCESS"}, {"checks": "ERROR"}]
        found = self.look(NOW)
        self.assertEqual((found["scanners"], found["failed"]), (7048, 3))
        self.assertEqual(self.github.scanned, [SECRET, SHOP])
        self.github.pages[SHOP] = (None, "HTTP 502")
        self.assertEqual(self.look(NOW + HALF_HOUR)["scanners"], 7048)
        self.assertEqual(self.github.scanned, [SECRET, SHOP, SHOP])

    def test_a_rate_limit_keeps_the_number_of_a_scanner_and_the_next_look_asks_again(self):
        self.github.add(SHOP, {}, notices=None)
        page = ("HTTP/2.0 200 OK\r\n\r\n[{}]", "")
        self.github.pages = {SHOP: page}
        self.assertEqual(self.look(NOW)["scanners"], 1)
        for at, said in enumerate(("gh: API rate limit exceeded for user ID 1. (HTTP 403)", "gh: You have exceeded a secondary rate limit. (HTTP 403)"), 1):
            self.github.pages[SHOP] = (None, said)
            with self.subTest(said=said):
                self.assertEqual(self.look(NOW + at * HALF_HOUR)["scanners"], 1)
        self.github.pages[SHOP] = page
        self.look(NOW + 3 * HALF_HOUR)
        self.assertEqual(self.github.scanned, [SHOP] * 4)

    def test_without_any_number_of_a_scanner_the_number_is_unknown(self):
        self.github.add(SHOP, {}, notices=None)
        self.github.pages = {SHOP: ('HTTP/2.0 200 OK\r\nLink: <https://api.github.com/x?after=a>; rel="next"\r\n\r\n[{}]', "")}
        self.assertIsNone(self.look(NOW)["scanners"])


class TestTimer(BacklogCase):
    def test_every_answer_counts_into_the_share_of_the_hourly_limit_and_past_it_nothing_is_asked(self):
        self.github.add(SHOP, {})
        run = sampler.counting(self.places.out, self.github.graph)
        body = documents.query(["isPrivate isFork"], [SHOP])
        with mock.patch.object(sampler.time, "time", return_value=NOW):
            self.assertEqual(run(body)[1], "")
            state = json.loads((self.places.out / sampler.STATE).read_text(encoding="utf-8"))
            self.assertEqual((state["spent"], state["limit"]), (1, 5000))
            (self.places.out / sampler.STATE).write_text(json.dumps({**state, "spent": 500}), encoding="utf-8")
            self.assertEqual(run(body), (None, "rate budget"))
        self.assertEqual(len(self.github.asked), 1)

    def test_the_timer_of_the_sampler_looks_without_a_session(self):
        self.github.add(SHOP, {"001-a.md": requirement(1, 0, 2)})
        self.sampled(NOW, "")
        argv = ["github.py", "--out", str(self.places.out), "--sources", str(self.root / "sources.json"), "--council", str(self.places.council), "--cloudstat", str(self.root / "cloudstat.py")]
        parts = {"sample": mock.DEFAULT, "gh_graphql": self.github.graph}
        with mock.patch("sys.argv", argv), mock.patch.multiple(sampler, **parts), mock.patch.object(sampler.github_belts, "sync"), mock.patch.object(sampler.cloud_agents, "sync"), mock.patch.object(sampler.cloudparts, "sync"), \
                mock.patch.object(sampler.backlog_scanners, "gh_page", self.github.page), mock.patch.object(sampler.time, "time", return_value=NOW):
            self.assertEqual(sampler.main(), 0)
        found = json.loads((self.places.out / backlog.OUTPUT).read_text(encoding="utf-8"))
        self.assertEqual(self.ids(found), [f"document:{SHOP}:001-a"])


if __name__ == "__main__":
    unittest.main()
