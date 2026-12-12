from __future__ import annotations

import json
import re
import tempfile
import time
import unittest
from pathlib import Path

from hub_case import HubCase
from hub_support import key
from kvb_orchestrator import belts as belt_module
from kvb_orchestrator import humans
from kvb_orchestrator.belts import (
    AGENTS,
    DAY,
    HUMANS,
    MONTH,
    BeltBook,
    Member,
    agent_key,
    agent_score,
    audit_item,
    belts,
    human_key,
    human_score,
    overrides,
    ranked,
    search_query,
)
from kvb_orchestrator.errors import ToolError

NOW = 1_800_000_000.0
LOGIN = "kevin"
ALICE = human_key("alice", False)
BOB = human_key("bob", False)
OPERATOR = human_key(LOGIN, True)


def prs(owner: str, count: int, month: str = "2026-11") -> list[dict]:
    return [{"owner": owner, "month": month}] * count


def unscoped(query: str) -> bool:
    words = query.split()
    return {f"author:{LOGIN}", "type:pr", "is:merged"} <= set(words) and not any(re.match(r"(repo|org|user):", word) for word in words)


def written(found: dict[str, dict], names: list[str]) -> dict[str, dict]:
    with tempfile.TemporaryDirectory() as scratch:
        book = BeltBook(Path(scratch) / "belts.json")
        book.write(found, NOW, "")
        return book.shown(names, {})


class TestBands(unittest.TestCase):
    def test_a_pool_spreads_from_white_at_the_lowest_to_black_at_the_highest(self):
        cases = {
            1: ["White"],
            2: ["White", "Black"],
            5: ["White", "Orange", "Blue", "Brown", "Black"],
            9: ["White", "Yellow", "Orange", "Purple", "Blue", "Green", "Brown", "Red", "Black"],
            12: ["White", "Yellow", "Yellow", "Orange", "Purple", "Blue", "Blue", "Green", "Brown", "Red", "Red", "Black"],
        }
        for size, expected in cases.items():
            found = ranked({f"m{index:02}": float(index * 7) for index in range(size)})
            with self.subTest(size=size):
                self.assertEqual([found[f"m{index:02}"] for index in range(size)], expected)

    def test_a_place_half_way_between_two_belts_takes_the_higher(self):
        found = ranked({f"m{index:02}": float(index) for index in range(17)})
        self.assertEqual((found["m01"], found["m03"]), ("Yellow", "Orange"))

    def test_equal_scores_share_the_place_of_the_members_scoring_lower(self):
        self.assertEqual(ranked({"a": 1.0, "b": 5.0, "c": 5.0}), {"a": "White", "b": "Blue", "c": "Blue"})
        self.assertEqual(ranked({"a": 1.0, "b": 5.0, "c": 6.0}), {"a": "White", "b": "Blue", "c": "Black"})

    def test_humans_and_agents_rank_in_their_own_pools(self):
        members = [Member("github:low", HUMANS, 1, NOW), Member("github:high", HUMANS, 2, NOW), Member("Docs", AGENTS, 100, NOW), Member("Stage", AGENTS, 200, NOW)]
        found = belts(members, {}, NOW)
        self.assertEqual(found["github:high"]["belt"], found["Stage"]["belt"])
        shared = ranked({member.key: member.score for member in members})
        self.assertNotEqual(shared["github:high"], found["github:high"]["belt"])

    def test_activity_is_an_event_within_thirty_days(self):
        members = [Member("github:recent", HUMANS, 1, NOW - 29 * DAY), Member("github:gone", HUMANS, 9, NOW - 31 * DAY), Member("github:never", HUMANS, 9, None)]
        self.assertEqual(list(belts(members, {}, NOW)), ["github:recent"])

    def test_a_bot_gets_no_belt(self):
        self.assertEqual(belts([Member("github:dependabot", HUMANS, 99, NOW), Member("github:kevin", HUMANS, 1, NOW)], {}, NOW).keys(), {"github:kevin"})


class TestScores(unittest.TestCase):
    def test_the_contributor_fixture_scores_foreign_and_own_prs_reviews_and_months(self):
        merged = prs("infinito-nexus", 11, "2026-09") + prs(LOGIN, 40, "2026-10")
        self.assertEqual(human_score(LOGIN, merged, prs("someone", 4, "2026-11")), 64)

    def test_an_own_repository_counts_half_a_foreign_one_three(self):
        self.assertEqual(human_score(LOGIN, prs(LOGIN.upper(), 2), []), 2)
        self.assertEqual(human_score(LOGIN, prs("other", 2), []), 7)

    def test_the_search_covers_every_repository(self):
        self.assertTrue(unscoped(search_query(LOGIN)))

    def test_negative_control_a_login_carrying_a_qualifier_is_refused_by_the_search(self):
        self.assertFalse(unscoped(f"author:{LOGIN} type:pr is:merged repo:infinito-nexus/core"))
        for login in (f"{LOGIN} repo:infinito-nexus/core", f"{LOGIN}+org:infinito-nexus", "user:kevin"):
            with self.subTest(login=login), self.assertRaises(ValueError):
                search_query(login)

    def test_an_agent_scores_its_commits_done_tasks_and_lifetime_months(self):
        self.assertEqual(agent_score(3, 2, 2.5 * MONTH), 11)
        self.assertEqual(agent_score(0, 0, 0.5 * MONTH), 0)


class TestOverrides(unittest.TestCase):
    def test_the_file_names_a_belt_per_key_and_wins_over_the_score(self):
        filed = overrides("# operator\ngithub:alice: Black\n\nStage 2.0: purple\n")
        self.assertEqual(filed, {"github:alice": "Black", "Stage 2.0": "Purple"})
        found = belts([Member("github:alice", HUMANS, 0, NOW), Member("github:bob", HUMANS, 9, NOW)], filed, NOW)
        self.assertEqual((found["github:alice"]["belt"], found["github:alice"]["override"]), ("Black", True))
        self.assertFalse(found["github:bob"]["override"])

    def test_the_signed_field_wins_over_the_file_and_the_score(self):
        with tempfile.TemporaryDirectory() as scratch:
            book = BeltBook(Path(scratch) / "belts.json")
            book.write(belts([Member(ALICE, HUMANS, 0, NOW), Member(BOB, HUMANS, 9, NOW)], {ALICE: "Black"}, NOW), NOW, "")
            filed, scored = book.shown([], {})[ALICE]["belt"], book.shown([], {})[BOB]["belt"]
            shown = book.shown([], {ALICE: "Blue", BOB: "Yellow", "github:carol": "Green"})
        self.assertEqual(filed, "Black")
        self.assertEqual({name: (shown[name]["belt"], shown[name]["override"]) for name in (ALICE, BOB, "github:carol")}, {ALICE: ("Blue", True), BOB: ("Yellow", True), "github:carol": ("Green", True)})
        self.assertNotEqual(scored, "Yellow")
        self.assertEqual((shown["github:carol"]["pool"], shown["github:carol"]["score"]), (HUMANS, None))

    def test_negative_control_without_the_override_the_score_decides(self):
        self.assertEqual(belts([Member("github:alice", HUMANS, 0, NOW), Member("github:bob", HUMANS, 9, NOW)], {}, NOW)["github:alice"]["belt"], "White")

    def test_an_agent_named_with_its_session_suffix_sets_the_belt_of_the_scored_agent_and_adds_no_other(self):
        filed = overrides("Skills session: black\nDocs: blue\n")
        self.assertEqual(filed, {"Skills": "Black", "Docs": "Blue"})
        found = belts([Member("Skills", AGENTS, 0, NOW), Member("Docs", AGENTS, 9, NOW)], filed, NOW)
        self.assertEqual(sorted(found), ["Docs", "Skills"])
        self.assertEqual((found["Skills"]["belt"], found["Skills"]["override"]), ("Black", True))

    def test_an_unknown_belt_or_a_broken_line_is_refused_with_its_line(self):
        cases = (
            ("github:alice: Pink", "line 1: Pink is no belt"),
            ("x\ngithub:alice Black", "line 1: expected"),
            ("Skills: black\nSkills session: blue", "line 2: Skills is set by an earlier line"),
            ("Operator session: black", "line 1: the agent name Operator session reads as the human key Operator"),
        )
        for text, words in cases:
            with self.subTest(text=text), self.assertRaisesRegex(ToolError, words):
                overrides(text)


class TestCache(unittest.TestCase):
    def test_a_second_run_within_a_day_from_the_same_overrides_reuses_the_file_and_the_same_inputs_give_the_same_bytes(self):
        found = belts([Member("github:a", HUMANS, 1, NOW), Member("Docs", AGENTS, 3, NOW)], {}, NOW)
        with tempfile.TemporaryDirectory() as scratch:
            book = BeltBook(Path(scratch) / "belts.json")
            self.assertFalse(book.fresh(NOW, "a"))
            book.write(found, NOW, "a")
            first = book.file.read_bytes()
            self.assertTrue(book.fresh(NOW + DAY - 1, "a"))
            self.assertFalse(book.fresh(NOW + DAY - 1, "b"))
            self.assertFalse(book.fresh(NOW + DAY, "a"))
            book.write(belts([Member("Docs", AGENTS, 3, NOW), Member("github:a", HUMANS, 1, NOW)], {}, NOW), NOW, "a")
            self.assertEqual(book.file.read_bytes(), first)
            self.assertEqual(set(book.read()), {"computed_at", "overrides", "belts"})

    def test_a_corrupt_or_misshaped_file_counts_as_absent(self):
        texts = (
            "{", "[]", json.dumps({"computed_at": True, "overrides": "", "belts": {}}), json.dumps({"computed_at": NOW, "belts": {}}),
            json.dumps({"computed_at": NOW, "overrides": "", "belts": {"x": {"belt": "Pink", "pool": AGENTS, "override": False}}}),
            json.dumps({"computed_at": NOW, "overrides": "", "belts": {"x": {"belt": "Blue", "override": False}}}),
        )
        with tempfile.TemporaryDirectory() as scratch:
            book = BeltBook(Path(scratch) / "belts.json")
            for text in texts:
                with self.subTest(text=text):
                    book.file.write_text(text, encoding="utf-8")
                    self.assertIsNone(book.read())
                    self.assertFalse(book.fresh(NOW, ""))
                    self.assertEqual(book.shown(["Docs"], {}), {})

    def test_the_read_cache_follows_a_rewritten_file_and_a_linked_file_counts_as_absent(self):
        with tempfile.TemporaryDirectory() as scratch:
            book = BeltBook(Path(scratch) / "belts.json")
            book.write(belts([Member("Docs", AGENTS, 3, NOW)], {}, NOW), NOW, "")
            self.assertEqual(set(book.read()["belts"]), {"Docs"})
            book.write(belts([Member("Stage", AGENTS, 3, NOW)], {}, NOW), NOW, "")
            self.assertEqual(set(book.read()["belts"]), {"Stage"})
            elsewhere = Path(scratch) / "elsewhere.json"
            book.file.rename(elsewhere)
            book.file.symlink_to(elsewhere)
            self.assertIsNone(book.read())
            self.assertFalse(book.fresh(NOW, ""))

    def test_negative_control_a_wider_activity_window_counts_the_old_member(self):
        old = [Member("github:gone", HUMANS, 9, NOW - 31 * DAY)]
        self.assertEqual(belts(old, {}, NOW), {})
        original = belt_module.ACTIVE_DAYS
        belt_module.ACTIVE_DAYS = 60
        self.addCleanup(setattr, belt_module, "ACTIVE_DAYS", original)
        self.assertEqual(list(belts(old, {}, NOW)), ["github:gone"])


class TestKeys(unittest.TestCase):
    def test_the_operator_and_a_person_with_the_same_login_rank_as_two_members(self):
        found = belts([Member(OPERATOR, HUMANS, 1, NOW), Member(human_key(LOGIN, False), HUMANS, 9, NOW)], {}, NOW)
        self.assertEqual(len(found), 2)
        self.assertNotEqual(found[OPERATOR]["belt"], found[human_key(LOGIN, False)]["belt"])

    def test_an_agent_whose_key_is_a_human_key_takes_no_belt_while_a_plain_agent_does(self):
        members = [Member(agent_key("Operator session"), AGENTS, 50, NOW), Member(agent_key("github:alice"), AGENTS, 60, NOW), Member("Docs", AGENTS, 3, NOW), Member(ALICE, HUMANS, 1, NOW)]
        found = belts(members, {}, NOW)
        self.assertEqual({name: entry["pool"] for name, entry in found.items()}, {"Docs": AGENTS, ALICE: HUMANS})
        self.assertEqual(found[ALICE]["score"], 1)

    def test_a_name_whose_agent_key_is_a_human_key_reads_no_belt_under_that_name(self):
        found = belts([Member(OPERATOR, HUMANS, 1, NOW), Member(ALICE, HUMANS, 2, NOW), Member("Docs", AGENTS, 3, NOW)], {}, NOW)
        shown = written(found, ["Operator session", "github:alice session", "Docs session"])
        self.assertNotIn("Operator session", shown)
        self.assertNotIn("github:alice session", shown)
        self.assertEqual(shown["Docs session"], shown["Docs"])

    def test_an_agent_named_with_or_without_the_session_suffix_reads_the_one_belt_another_agent_none(self):
        shown = written(belts([Member(agent_key("Docs session"), AGENTS, 3, NOW)], {}, NOW), ["Docs session", "Docs", "Docs (robot)", "Stage session"])
        self.assertEqual(shown["Docs session"], shown["Docs"])
        self.assertEqual(shown["Docs (robot)"], shown["Docs"])
        self.assertNotIn("Stage session", shown)

    def test_negative_control_without_the_names_the_suffixed_name_finds_no_belt(self):
        self.assertNotIn("Docs session", written(belts([Member(agent_key("Docs session"), AGENTS, 3, NOW)], {}, NOW), []))


class TestSignedBelt(HubCase):
    def setUp(self):
        super().setUp()
        self.signer = self.pin()
        self.alice = self.person("Alice", "alice")
        self.book = self.httpd.hub.belt_book
        self.book.write(belts([Member(ALICE, HUMANS, 0, NOW), Member(BOB, HUMANS, 9, NOW)], {ALICE: "Yellow"}, NOW), NOW, "")

    def person(self, name: str, github: str) -> str:
        return self.httpd.hub.humans.add({"name": name, "github": github, "openproject": "", "matrix": "" if github else "@nolog:matrix.example", "proof": None, "created_ts": time.time(), "scope": "external", "roles": ["guest"]})["id"]

    def proven(self, sign: str, route: str, fields: dict, signer) -> tuple[int, bytes]:
        status, _, body = self.post_json(sign, fields, self.guard(self.host))
        self.assertEqual(status, 200, body)
        proof = signer.proof(json.loads(body)["payload"], self.origin)
        status, _, body = self.post_json(route, {**fields, "proof": proof}, self.guard(self.host))
        return status, body

    def signed(self, belt: str, signer) -> tuple[int, bytes]:
        return self.proven(humans.BELT_SIGN, humans.BELT_ROUTE, {"principal": self.alice, "belt": belt}, signer)

    def identity(self, action: str, value: str, person: str) -> None:
        status, body = self.proven(humans.IDENTITIES_SIGN, humans.IDENTITIES_ROUTE, {"action": action, "identity": "github", "value": value, "person": person}, self.signer)
        self.assertEqual(status, 200, body)

    def served_state(self) -> dict:
        status, _, body = self.get("/api/state")
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def shown(self, belt_key: str) -> tuple[str, bool]:
        entry = self.served_state()["belts"][belt_key]
        return entry["belt"], entry["override"]

    def restart(self) -> None:
        with self.book.lock:
            self.book.verified = None
            self.book.slots = {}

    def test_a_signed_belt_wins_over_the_file_and_the_score_and_the_sheet_reads_it(self):
        self.assertEqual(self.shown(ALICE), ("Yellow", True))
        status, body = self.signed("Blue", self.signer)
        self.assertEqual(status, 200, body)
        self.assertEqual(self.shown(ALICE), ("Blue", True))
        self.assertEqual(self.shown(BOB)[1], False)
        [node] = self.served_state()["humans"]["people"]
        newest = self.httpd.hub.audit.item_rows(audit_item(self.alice))[0]["seq"]
        self.assertEqual(node["person"]["belt"], {"key": ALICE, "after": newest, "signed": "Blue"})

    def test_an_unsigned_post_is_refused_with_403_and_keeps_nothing(self):
        for payload in ({"principal": self.alice, "belt": "Black"}, {"principal": self.alice, "belt": "Black", "proof": None}):
            with self.subTest(payload=payload):
                status, _, body = self.post_json(humans.BELT_ROUTE, payload, self.guard(self.host))
                self.assertEqual(status, 403, body)
        self.assertFalse(self.book.signed_file.exists())
        self.assertEqual(self.shown(ALICE), ("Yellow", True))

    def test_a_key_the_operator_never_pinned_is_refused_with_403(self):
        status, body = self.signed("Black", key(-8, "stranger"))
        self.assertEqual(status, 403, body)
        self.assertFalse(self.book.signed_file.exists())
        self.assertEqual(self.shown(ALICE), ("Yellow", True))

    def test_a_proof_is_used_once(self):
        fields = {"principal": self.alice, "belt": "Blue"}
        _, _, body = self.post_json(humans.BELT_SIGN, fields, self.guard(self.host))
        posted = {**fields, "proof": self.signer.proof(json.loads(body)["payload"], self.origin)}
        self.assertEqual(self.post_json(humans.BELT_ROUTE, posted, self.guard(self.host))[0], 200)
        self.assertEqual(self.post_json(humans.BELT_ROUTE, posted, self.guard(self.host))[0], 403)

    def test_a_signed_file_written_back_from_before_a_later_change_sets_nothing(self):
        self.assertEqual(self.signed("Blue", self.signer)[0], 200)
        older = self.book.signed_file.read_bytes()
        self.assertEqual(self.signed("Black", self.signer)[0], 200)
        self.restart()
        self.assertEqual(self.shown(ALICE), ("Black", True))
        self.book.signed_file.write_bytes(older)
        self.restart()
        self.assertEqual(self.shown(ALICE), ("Yellow", True))

    def test_a_cleared_belt_lets_the_file_decide_again(self):
        self.assertEqual(self.signed("Blue", self.signer)[0], 200)
        self.assertEqual(self.signed("", self.signer)[0], 200)
        self.assertEqual(self.shown(ALICE), ("Yellow", True))

    def test_a_removed_person_keeps_no_override(self):
        self.assertEqual(self.signed("Blue", self.signer)[0], 200)
        self.httpd.hub.humans.remove(self.alice)
        self.assertEqual(self.shown(ALICE), ("Yellow", True))

    def test_a_changed_github_login_drops_the_belt_signed_for_the_old_one(self):
        self.assertEqual(self.signed("Blue", self.signer)[0], 200)
        self.identity("assign", "alice2", self.alice)
        self.assertEqual(self.shown(ALICE), ("Blue", True))
        self.identity("release", "alice", "")
        self.assertEqual(self.shown(ALICE), ("Yellow", True))
        self.assertNotIn(human_key("alice2", False), self.served_state()["belts"])

    def test_a_person_without_a_github_login_or_an_unknown_belt_has_nothing_to_sign(self):
        for fields in ({"principal": self.person("Nolog", ""), "belt": "Blue"}, {"principal": self.alice, "belt": "Pink"}):
            with self.subTest(fields=fields):
                status, _, body = self.post_json(humans.BELT_SIGN, fields, self.guard(self.host))
                self.assertEqual(status, 400, body)


if __name__ == "__main__":
    unittest.main()
