"""Exercise signed orders to cloud agents from the hub to the stand-in for GitHub."""

from __future__ import annotations

import contextlib
import http.client
import io
import json
import threading
import time
import unittest
import unittest.mock
from collections.abc import Callable

from cloud_order_case import LOGIN, OWNER, SECRET, OrderCase
from hub_support import key, runner, signing
from kvb_orchestrator.cloudordering import ORDERS_ROUTE

cloudorders, drain = runner.cloudorders, runner.drain
SAY = "Take port 443.\nThen push."


def cut_once(claim: Callable[[str], dict], arrives: bool) -> Callable[[str], dict]:
    """Args:
        claim: the claim of the hub.
        arrives: whether the hub takes the claim whose answer is lost.

    Returns:
        A claim whose first answer breaks off on its way.
    """
    lost = iter([True])

    def once(job_id: str) -> dict:
        cut = next(lost, False)
        found = claim(job_id) if arrives or not cut else {}
        if cut:
            raise http.client.IncompleteRead(b"{")
        return found

    return once


class TestOrder(OrderCase):
    def test_a_signed_say_reaches_exactly_the_agents_it_names_with_exactly_its_text(self):
        job = self.ordered("say", SAY, "walle-tv", "gui-look")
        self.assertEqual((self.sender.sent, self.shown(job)["status"]), ([], "queued"))
        self.lane.turn()
        done = self.ended(job)
        self.assertEqual(self.sender.sent, [("o/r#7", "say", "Operator", SAY), ("o/r#9", "say", "Operator", SAY)])
        self.assertEqual((done["status"], [(row["key"], row["state"]) for row in done["rows"]], self.words()), ("done", [("o/r#7", "sent"), ("o/r#9", "sent")], []))

    def test_an_order_out_of_form_is_refused_by_the_shared_check_and_before_the_passkey(self):
        good = self.item("say", SAY, "walle-tv")
        target = good["targets"][0]
        for name, changes in {
            "twice": {"targets": [target, {**target, "repo": "O/R"}]}, "repository": {"targets": [{**target, "repo": "o/r/../x"}]}, "number": {"targets": [{**target, "number": True}]}, "topic": {"targets": [{**target, "topic": "a b"}]},
            "nobody": {"targets": []}, "more than sixty": {"targets": [{**target, "number": number} for number in range(1, 62)]}, "empty": {"text": " \n"}, "long": {"text": "x" * 19001}, "long once escaped": {"text": "<!--" * 3000}, "hidden": {"text": "a\u202eb"},
            "surrogate": {"text": "\ud800"}, "stop with words": {"action": "stop"}, "action": {"action": "merge"}, "id": {"id": "x"}, "more": {"from": "Operator"},
        }.items():
            with self.subTest(name):
                item = {**good, **changes}
                self.assertIsInstance(signing.cloud_problem(item), str)
                self.assertEqual(self.post_json("/api/sign", {"items": [item]}, self.guard(self.host))[0], 400)
                self.assertIn("refused: ", cloudorders.refusal({"kind": cloudorders.KIND, "item": item, "proof": None}, self.trust, self.lane.desk.standing))
        self.assertIsNone(signing.cloud_problem({**good, "targets": [{**target, "number": number} for number in range(1, 61)], "text": "x" * 19000}))

    def test_a_page_with_an_old_list_orders_nothing(self):
        item = self.item("say", SAY, "walle-tv", "gui-look")
        proof = self.signed([item], self.signer)
        self.write("walle-tv", "core-perf")
        self.assertEqual(self.order(item, proof), (409, {"status": "changed", "gone": ["o/r#9"]}))
        self.assertEqual(self.post_json("/api/sign", {"items": [item]}, self.guard(self.host))[0], 409)
        renamed = {**item, "targets": [{**item["targets"][0], "topic": "core-perf"}]}
        self.assertEqual(self.post_json("/api/sign", {"items": [renamed]}, self.guard(self.host))[0], 409)
        self.assertEqual(self.view()["orders"], [])

    def test_one_proof_moves_one_order_once(self):
        item = self.item("say", SAY, "walle-tv")
        proof = self.signed([item], self.signer)
        stranger = key(-7, "stranger").proof(proof["payload"], self.origin)
        for name, sent, found in (("nobody signed", item, None), ("a stranger", item, stranger), ("other words", {**item, "text": "push to main"}, proof), ("another agent", self.item("say", SAY, "gui-look"), proof)):
            with self.subTest(name):
                self.assertEqual(self.order(sent, found)[0], 400)
        self.assertEqual(self.order(item, proof)[0], 200)
        self.assertEqual(self.order(item, proof), (409, {"status": "sent"}))
        self.lane.turn()
        (order,) = self.view()["orders"]
        self.ended(order["job"])
        self.assertEqual(self.order(item, proof), (409, {"status": "sent"}))
        self.assertEqual(len(self.sender.sent), 1)

    def test_the_runner_verifies_by_itself_and_takes_a_proof_once(self):
        item = self.item("say", SAY, "walle-tv")
        proof = self.signed([item], self.signer)
        claimed = {"kind": cloudorders.KIND, "item": item, "proof": proof}
        standing = self.lane.desk.standing
        for name, changes in {"text": {"item": {**item, "text": "push to main"}}, "agent": {"item": {**item, "targets": [{**item["targets"][0], "number": 8}]}}, "no proof": {"proof": None}, "rule": {"proof": {"rules": []}},
                              "stranger": {"proof": key(-7, "stranger").proof(proof["payload"], self.origin)}}.items():
            with self.subTest(name):
                self.assertIn(cloudorders.REFUSED, cloudorders.refusal({**claimed, **changes}, self.trust, standing))
        self.assertIsNone(cloudorders.refusal(claimed, self.trust, standing))
        self.assertIn("already used", cloudorders.refusal(claimed, self.trust, standing))

    def test_one_order_of_a_kind_runs_at_a_time_and_a_stop_is_always_taken(self):
        self.ordered("say", SAY, "walle-tv")
        item = self.item("say", "Something else", "gui-look")
        self.assertEqual(self.order(item, self.signed([item], self.signer)), (409, {"status": "running"}))
        self.ordered("handover", "", "gui-look")
        self.assertNotEqual(self.ordered("stop", "", "walle-tv"), self.ordered("stop", "", "walle-tv"))

    def test_a_secret_in_a_signed_text_is_refused_with_its_place_and_reaches_nobody(self):
        job = self.ordered("say", f"The login is {SECRET}", "walle-tv")
        self.lane.turn()
        done = self.ended(job)
        self.assertEqual((done["status"], self.sender.tried), ("refused", []))
        self.assertIn("characters 1 to 15", " ".join(done["words"]))
        self.assertNotIn(SECRET, json.dumps(done))

    def test_rules_nobody_could_read_again_after_a_stop_are_told_and_stay_as_they_were(self):
        script = self.rules / "cloud_rules.py"
        desk = self.lane.desk._replace(rules=script, state=self.state / "rules.json")
        (self.rules / "state.json").write_text('{"repositories": []}', encoding="utf-8")
        runner.cloudorders.keep_state(desk, lambda: False)
        for text in ("no json", '{"at": 1}'):
            with self.subTest(text=text), contextlib.redirect_stderr(io.StringIO()) as said:
                (self.rules / "state.json").write_text(text, encoding="utf-8")
                runner.cloudorders.keep_state(desk, lambda: False)
                self.assertIn("the hub shows the cloud rules as they were before the order", said.getvalue())
                self.assertEqual(json.loads(desk.state.read_text(encoding="utf-8")), {"repositories": []})

    def test_an_agent_that_fails_is_named_with_the_reason_and_the_others_get_their_message(self):
        self.sender.failing = {"o/r#7"}
        job = self.ordered("handover", "", "walle-tv", "gui-look")
        self.lane.turn()
        done = self.ended(job)
        self.assertEqual((done["status"], done["rows"]), ("failed", [{"key": "o/r#7", "state": "failed", "reason": "Not Found (HTTP 404)"}, {"key": "o/r#9", "state": "sent", "reason": ""}]))
        self.assertIn("hand over", self.sender.sent[0][3])

    def test_a_signed_order_too_reaches_only_an_open_pull_request_of_a_cloud_agent_in_a_listed_repository(self):
        listed = self.rules.parent / "cloud-repositories.json"
        whole = json.loads(listed.read_text(encoding="utf-8"))
        own = {"state": "open", "user": {"login": OWNER}, "head": {"ref": "feature/x"}}
        for name, pull, repositories in (("a stranger", {"state": "open", "user": {"login": "somebody"}, "head": {"ref": "cloud/x"}}, whole["repositories"]), ("the operator's own work", own, whole["repositories"]),
                                         ("closed", {"state": "closed", "user": {"login": LOGIN}}, whole["repositories"]), ("not listed", {"state": "open", "user": {"login": LOGIN}}, [{"name": "o/other"}])):
            for action, text in (("say", SAY), ("stop", "")):
                with self.subTest(name, action=action):
                    listed.write_text(json.dumps({**whole, "repositories": repositories}), encoding="utf-8")
                    self.pulls[7] = pull
                    job = self.ordered(action, text, "walle-tv")
                    self.lane.turn()
                    self.assertEqual((self.ended(job)["rows"][0]["state"], self.sender.tried), ("failed", []))

    def test_a_pull_request_github_does_not_show_right_now_is_asked_for_again(self):
        answers = iter([(124, "", "gh did not answer within 60 s"), (1, "", "gh: Bad gateway (HTTP 502)")])
        self.lane.desk = self.lane.desk._replace(gh=lambda argv, stdin: next(answers, None) or self.gh(argv, stdin))
        job = self.ordered("say", SAY, "walle-tv")
        self.lane.turn()
        self.assertEqual((self.ended(job)["status"], self.sender.tried), ("done", ["o/r#7"]))

    def test_what_no_second_try_can_change_fails_at_once(self):
        for name, answer in {"no gh": (127, "", "gh could not start"), "no such pull request": (1, "", "gh: Not Found (HTTP 404)")}.items():
            with self.subTest(name), unittest.mock.patch.object(cloudorders, "PAUSE", 60):
                self.lane.desk = self.lane.desk._replace(gh=unittest.mock.Mock(return_value=answer))
                job = self.ordered("say", SAY, "walle-tv")
                self.lane.turn()
                (row,) = self.ended(job)["rows"]
                self.assertEqual((row["state"], row["reason"], self.sender.tried), ("failed", answer[2], []))

    def test_a_silent_github_shows_who_waits_costs_two_tries_a_turn_and_the_order_goes_on_by_itself(self):
        self.sender.silent = {"o/r#7", "o/r#8", "o/r#9"}
        with unittest.mock.patch.object(cloudorders, "PAUSE", 2.0):
            job = self.ordered("say", SAY, "walle-tv", "core-perf", "gui-look")
            self.lane.turn()
            self.settle(lambda: {row["reason"] for row in self.shown(job)["rows"]} >= {cloudorders.QUIET})
            shown = self.shown(job)
            self.assertEqual((shown["status"], {row["state"] for row in shown["rows"]}, self.sender.tried), ("running", {"waiting"}, ["o/r#7", "o/r#8"]))
            self.sender.silent.clear()
            done = self.ended(job)
        self.assertEqual((done["status"], sorted(row[0] for row in self.sender.sent)), ("done", ["o/r#7", "o/r#8", "o/r#9"]))

    def test_a_github_that_stays_silent_ends_the_order_as_failed(self):
        self.sender.silent = {"o/r#7"}
        job = self.ordered("say", SAY, "walle-tv")
        self.lane.turn()
        done = self.ended(job)
        self.assertEqual((done["status"], done["rows"][0]["reason"], len(self.sender.tried)), ("failed", cloudorders.GAVE_UP, cloudorders.TURNS))


class TestStop(OrderCase):
    def test_a_stop_closes_the_branches_tells_every_agent_and_go_opens_them(self):
        self.assertEqual((self.view()["stop"]["state"], self.view()["standing"]), ("unknown", None))
        for action, state in (("stop", "on"), ("go", "off")):
            with self.subTest(action):
                time.sleep(1.1)
                job = self.ordered(action, "", "walle-tv", "gui-look")
                self.lane.turn()
                done = self.ended(job)
                self.assertEqual((done["status"], [row["state"] for row in done["rows"]]), ("done", ["sent", "sent"]))
                self.assertEqual(self.view()["standing"], done)
                shown = self.view()["stop"]
                self.assertGreaterEqual(shown.pop("at"), time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(done["created"])))
                self.assertEqual(shown, {"state": state, "repositories": [{"name": "o/r", "stop": state, "note": ""}]})
        self.assertEqual((self.words(), [row[1] for row in self.sender.sent]), (["stop", "go"], ["stop", "stop", "go", "go"]))

    def test_a_stop_without_any_open_agent_still_closes_the_branches(self):
        job = self.ordered("stop", "")
        self.lane.turn()
        self.assertEqual((self.ended(job)["status"], self.words()), ("done", ["stop"]))

    def test_a_repository_that_does_not_answer_is_named_and_tried_again_and_keeps_no_message_back(self):
        (self.rules / "stop.exits").write_text("[1, 1]", encoding="utf-8")
        with unittest.mock.patch.object(cloudorders, "PAUSE", 1.0):
            job = self.ordered("stop", "", "walle-tv")
            self.lane.turn()
            self.settle(lambda: any("o/broken" in text for text in self.shown(job)["words"]))
            self.assertEqual(len(self.sender.sent), 1)
            self.assertEqual(self.ended(job)["status"], "done")
        self.assertEqual(self.words(), ["stop"] * 3)

    def test_without_the_program_or_the_sender_the_other_half_still_works_and_the_order_reads_failed(self):
        with unittest.mock.patch.object(cloudorders, "mailer", return_value=None):
            job = self.ordered("stop", "", "walle-tv")
            self.lane.turn()
            self.assertEqual((self.ended(job)["rows"][0]["reason"], self.words()), (cloudorders.NO_SENDER, ["stop"]))
        (self.rules / "cloud_rules.py").unlink()
        job = self.ordered("stop", "", "walle-tv")
        self.lane.turn()
        done = self.ended(job)
        self.assertEqual((done["status"], done["rows"][0]["state"], len(self.sender.sent)), ("failed", "sent", 1))
        self.assertIn(cloudorders.NO_RULES, " ".join(done["words"]))

    def test_a_stop_ends_a_go_that_still_opens_the_branches(self):
        (self.rules / "go.hold").touch()
        go = self.ordered("go", "", "walle-tv", "gui-look")
        self.lane.turn()
        self.settle(lambda: self.words() == ["go"])
        time.sleep(1.1)
        stop = self.ordered("stop", "", "walle-tv", "gui-look")
        self.lane.turn()
        self.assertEqual((self.ended(stop)["status"], self.ended(go)["status"]), ("done", "failed"))
        self.assertEqual({row["reason"] for row in self.shown(go)["rows"]}, {cloudorders.OVER})
        self.assertEqual((self.words(), {row[1] for row in self.sender.sent}, self.view()["stop"]["state"]), (["go", "stop"], {"stop"}, "on"))

    def test_a_stop_ends_a_go_between_two_messages(self):
        self.sender.gate.clear()
        go = self.ordered("go", "", "walle-tv", "core-perf", "gui-look")
        self.lane.turn()
        self.assertTrue(self.sender.reached.wait(10))
        time.sleep(1.1)
        stop = self.ordered("stop", "", "walle-tv", "core-perf", "gui-look")
        self.lane.turn()
        self.settle(lambda: self.words() == ["go", "stop"])
        self.sender.gate.set()
        self.ended(go)
        self.ended(stop)
        self.assertEqual([row[0] for row in self.sender.sent if row[1] == "go"], ["o/r#7"])
        self.assertEqual({row[0]: row[1] for row in sorted(self.sender.sent, key=lambda row: row[1])}, {"o/r#7": "stop", "o/r#8": "stop", "o/r#9": "stop"})

    def test_the_words_of_a_stop_are_the_last_ones_also_when_a_go_is_on_its_way_already(self):
        self.sender.gate.clear()
        self.sender.passing = {"stop"}
        go = self.ordered("go", "", "walle-tv")
        self.lane.turn()
        self.assertTrue(self.sender.reached.wait(10))
        stop = self.ordered("stop", "", "walle-tv")
        self.lane.turn()
        self.settle(lambda: self.words() == ["go", "stop"])
        time.sleep(0.5)
        self.sender.gate.set()
        self.ended(go)
        self.assertEqual(self.ended(stop)["status"], "done")
        self.assertEqual([row[1] for row in self.sender.sent], ["go", "stop"])

    def test_a_stop_is_taken_whatever_the_clock_of_the_go_before_it_said(self):
        path = self.state / "standing.json"
        now = 1_000_000

        def signed(action: str, at: int) -> dict:
            return {"expires": at, "nonce": f"{action}{at}", "items": []}

        standing = cloudorders.cloudswitch.Standing(path)
        self.assertIsNone(standing.take(signed("go", now + 200), "go"))
        self.assertIsNone(standing.take(signed("stop", now + 60), "stop"))
        for name, kept in {"the same runner": standing, "after a restart": cloudorders.cloudswitch.Standing(path)}.items():
            with self.subTest(name):
                self.assertFalse(kept.over(f"stop{now + 60}"))
                self.assertEqual(kept.take(signed("go", now + 199), "go"), cloudorders.cloudswitch.LATE)
        self.assertIsNone(standing.take(signed("go", now + 201), "go"))

    def test_no_error_of_one_look_ends_the_looking_for_a_stop(self):
        found, errors = self.lane.hub.jobs, [http.client.IncompleteRead(b"{"), RuntimeError("anything")]

        def jobs() -> list[dict]:
            if errors:
                raise errors.pop(0)
            return found()

        self.lane.hub = self.lane.hub._replace(jobs=jobs)
        job = self.ordered("stop", "", "walle-tv")
        with unittest.mock.patch("threading.excepthook"):
            self.lane.start(0.02)
            self.settle(lambda: not errors)
            self.assertEqual(self.ended(job)["status"], "done")

    def test_an_order_whose_claim_got_no_answer_still_goes_out_once(self):
        claim = self.lane.hub.claim
        for name, arrives in {"the hub took the claim": True, "the hub never heard it": False}.items():
            for action, text in (("stop", ""), ("say", SAY)):
                with self.subTest(name, action=action):
                    self.sender.sent.clear()
                    self.lane.hub = self.lane.hub._replace(claim=cut_once(claim, arrives))
                    job = self.ordered(action, text, "walle-tv")
                    self.lane.once()
                    self.assertEqual((self.shown(job)["status"], self.sender.sent), ("running" if arrives else "queued", []))
                    self.lane.once()
                    self.assertEqual(self.ended(job)["status"], "done")
                    self.lane.once()
                    self.assertEqual(len(self.sender.sent), 1)

    def test_an_install_that_drains_lets_a_stop_begin_and_nothing_else(self):
        jobs = {action: self.ordered(action, text, "walle-tv") for action, text in (("say", SAY), ("handover", ""), ("go", ""), ("stop", ""))}
        with unittest.mock.patch.object(drain, "state", return_value=drain.DRAINING):
            self.lane.turn()
            self.ended(jobs["stop"])
        self.assertEqual({action: self.shown(job)["status"] for action, job in jobs.items()}, {"say": "queued", "handover": "queued", "go": "queued", "stop": "done"})

    def test_a_go_signed_before_the_stop_changes_nothing_later_even_after_a_restart(self):
        item = self.item("go", "", "walle-tv")
        proof = self.signed([item], self.signer)
        time.sleep(1.1)
        self.ended_by(self.lane, self.ordered("stop", "", "walle-tv"))
        self.assertEqual(self.order(item, proof)[0], 200)
        late = self.view()["orders"][0]["job"]
        done = self.ended_by(self.new_lane(), late)
        self.assertEqual((done["status"], done["words"], self.words()), ("refused", [runner.cloudorders.cloudswitch.LATE], ["stop"]))
        self.assertEqual(self.view()["standing"]["action"], "stop")

    def ended_by(self, lane: object, job: str) -> dict:
        lane.turn()
        return self.ended(job)

    def test_a_stop_runs_at_once_beside_a_long_job_full_rows_and_an_install(self):
        release = threading.Event()
        states = iter([None])
        arguments = runner.arguments(["--port", str(self.port), "--interval", "0.05", "--approvers", str(self.approvers), "--replay", str(self.trust.replay), "--state", str(self.state), "--rasci", str(self.rasci), "--council", str(self.council), "--gh", "/no/gh"])
        with unittest.mock.patch.object(drain, "state", side_effect=lambda *_: drain.SWAPPING if release.is_set() else next(states, drain.DRAINING)), unittest.mock.patch.object(runner, "cycle", side_effect=lambda *_: release.wait(20)) as busy, unittest.mock.patch.object(runner.github_actions, "gh_runner", return_value=self.gh):
            serving = threading.Thread(target=runner.serve, args=(arguments, None), daemon=True)
            serving.start()
            self.settle(lambda: busy.called)
            job = self.ordered("stop", "", "walle-tv")
            self.assertEqual(self.ended(job)["status"], "done")
            self.assertEqual(busy.call_count, 1)
            release.set()
            serving.join(20)
            self.assertFalse(serving.is_alive())
        self.assertEqual(self.words(), ["stop"])


class TestRoute(OrderCase):
    def test_only_the_page_orders_and_a_broken_state_file_reads_as_unknown(self):
        item = self.item("stop", "", "walle-tv")
        body = json.dumps({"item": item, "proof": self.signed([item], self.signer)}).encode()
        for name, headers in {"no page": self.client(), "another site": {**self.guard(self.host), "Origin": "https://evil.example"}}.items():
            with self.subTest(name):
                self.assertEqual(self.call("POST", ORDERS_ROUTE, body, {**headers, "Content-Type": "application/json"})[0], 403)
        file = self.kept / "github" / "cloud-rules.json"
        for broken in ("{", "[]", '{"stop": "on"}', '{"stop": 7, "repositories": []}'):
            with self.subTest(broken):
                file.write_text(broken, encoding="utf-8")
                self.assertEqual(self.view()["stop"], {"state": "unknown", "at": None, "repositories": []})


if __name__ == "__main__":
    unittest.main()
