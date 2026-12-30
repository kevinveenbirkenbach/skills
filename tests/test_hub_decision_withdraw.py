from __future__ import annotations

import functools
import json
import subprocess
import threading
import time
import unittest.mock
from collections.abc import Callable
from pathlib import Path

from hub_case import HubCase
from hub_support import HUB
from kvb_orchestrator import callers, principalcalls, takingback
from kvb_orchestrator.fields import REASON_LIMIT
from kvb_orchestrator.records import iso_epoch

REASON = "the link in it opens no more"
ASKER = "Skills"
OTHER = "Main 2.0"
QUESTION = {"question": "Merge the hub?", "options": [{"label": "Merge", "description": "now"}, {"label": "Wait", "description": "later"}], "recommended": "Merge"}
PAGE_PROBE = Path(__file__).parent / "fixtures" / "pages" / "withdrawn-decision.js"
PAGE_SCRIPTS = ("page-constants.js", "page-dom.js", "page-alerts.js", "page-stream.js")


class DecisionCase(HubCase):
    def withdraw(self, decision_id: str, reason: str, caller: str) -> dict:
        return self.tool("decision_withdraw", {"id": decision_id, "reason": reason}, caller)

    def refusal(self, answer: dict) -> str:
        self.assertTrue(answer["isError"], answer)
        return answer["content"][0]["text"]

    def ask(self, caller: str, extra: dict) -> dict:
        return self.tool("decision_request", {**QUESTION, **extra}, caller)

    def asked(self, caller: str) -> str:
        answer = self.ask(caller, {})
        self.assertFalse(answer["isError"], answer)
        return answer["structuredContent"]["id"]

    def stored(self, decision_id: str) -> dict:
        return json.loads((self.state / "decisions.json").read_text(encoding="utf-8"))[decision_id]

    def listed(self) -> list[str]:
        return [row["id"] for row in self.snapshot()["decisions"]]

    def deck(self) -> list[str]:
        return [card["id"] for card in json.loads(self.get("/api/match")[2])["cards"]]

    def answer(self, decision_id: str, signer: object) -> int:
        """Returns:
            The HTTP status of the operator's signed pick of Merge, which then
            stands in its undo window.
        """
        items = [self.entry("decision", decision_id, "Merge", "")]
        return self.approve(items, json.loads(self.proven(items, signer))["proof"])[0]


class TestTakeBack(DecisionCase):
    def test_the_asking_agent_takes_its_open_decision_back_and_it_leaves_the_deck(self):
        decision_id = self.asked(ASKER)
        self.assertEqual((self.listed(), self.deck()), ([decision_id], [f"decision:{decision_id}"]))
        before = time.time()
        answer = self.withdraw(decision_id, REASON, ASKER)
        self.assertFalse(answer["isError"], answer)
        kept = answer["structuredContent"]
        self.assertEqual({key: kept[key] for key in ("id", "status", "withdrawn_reason", "withdrawn_by")}, {"id": decision_id, "status": "withdrawn", "withdrawn_reason": REASON, "withdrawn_by": ASKER})
        self.assertGreaterEqual(kept["withdrawn_ts"], int(before))
        self.assertEqual((self.listed(), self.deck()), ([], []))

    def test_the_operator_reads_who_took_it_back_when_and_why(self):
        decision_id = self.asked(ASKER)
        self.withdraw(decision_id, REASON, ASKER)
        decided = iso_epoch(self.stored(decision_id)["decided"])
        self.assertEqual(self.snapshot()["withdrawn"], [{"id": decision_id, "by": ASKER, "title": QUESTION["question"], "reason": REASON, "decided": decided}])
        [entry] = self.events("kinds=decision")["events"]
        self.assertEqual({key: entry["ref"][key] for key in ("status", "withdrawn_by", "withdrawn_reason", "withdrawn_ts")},
                         {"status": "withdrawn", "withdrawn_by": ASKER, "withdrawn_reason": REASON, "withdrawn_ts": decided})
        self.assertFalse(entry["waiting"])
        [row] = [row for row in self.httpd.hub.audit.rows() if row["kind"] == takingback.AUDIT]
        self.assertEqual((row["actor"], row["item"], json.loads(row["payload"])), (ASKER, f"decision:{decision_id}", {"by": ASKER, "reason": REASON, "title": QUESTION["question"]}))

    def test_the_history_and_an_open_hub_say_who_took_it_back_when_and_why(self):
        decision_id = self.asked(ASKER)
        self.withdraw(decision_id, REASON, ASKER)
        [entry] = self.events("kinds=decision")["events"]
        done = subprocess.run(["node", str(PAGE_PROBE), json.dumps(entry), json.dumps(self.snapshot()["withdrawn"]), *(str(HUB / "templates" / name) for name in PAGE_SCRIPTS)],
                              capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        shown = json.loads(done.stdout)
        words = f"withdrawn by {ASKER}: {REASON}"
        self.assertEqual(shown["pills"], ["withdrawn"])
        self.assertTrue(shown["body"][0].startswith(words), shown)
        self.assertEqual([float(ts) for ts in shown["times"]], [iso_epoch(self.stored(decision_id)["decided"])])
        self.assertEqual(shown["toasts"], [{"title": words, "lines": [QUESTION["question"]]}])

    def test_a_waiting_asker_reads_the_withdrawal(self):
        decision_id = self.asked(ASKER)
        self.assertNotIn("withdrawn_by", self.tool("decision_wait", {"id": decision_id, "timeout_seconds": 0})["structuredContent"])
        self.withdraw(decision_id, REASON, ASKER)
        state = self.tool("decision_wait", {"id": decision_id, "timeout_seconds": 0})["structuredContent"]
        self.assertEqual((state["status"], state["choice"], state["withdrawn_reason"], state["withdrawn_by"]), ("withdrawn", None, REASON, ASKER))

    def test_a_reason_that_is_no_short_visible_line_is_refused(self):
        decision_id = self.asked(ASKER)
        before = self.stored(decision_id)
        for reason in ("", "   ", "two\nlines", "x" * (REASON_LIMIT + 1), f"look{chr(0x200B)}alike"):
            with self.subTest(reason=reason[:12]):
                self.refusal(self.withdraw(decision_id, reason, ASKER))
        self.refusal(self.tool("decision_withdraw", {"id": decision_id}, ASKER))
        self.assertEqual(self.stored(decision_id), before)


class TestForeign(DecisionCase):
    def test_another_agent_takes_nothing_back(self):
        decision_id = self.asked(ASKER)
        before = self.stored(decision_id)
        self.assertEqual(self.refusal(self.withdraw(decision_id, REASON, OTHER)), takingback.FOREIGN.format(decision_id))
        named = self.tool("decision_withdraw", {"id": decision_id, "reason": REASON, "agent": ASKER}, OTHER)
        self.assertEqual(self.refusal(named), callers.MISMATCH.format("agent", ASKER, OTHER))
        self.assertEqual((self.stored(decision_id), self.deck()), (before, [f"decision:{decision_id}"]))

    def test_an_unbound_and_an_unsigned_session_take_nothing_back(self):
        decision_id = self.asked(ASKER)
        before = self.stored(decision_id)
        self.httpd.hub.caller_desk.bind_wait = 0
        call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "decision_withdraw", "arguments": {"id": decision_id, "reason": REASON, "agent": ASKER}}}
        unbound = json.loads(self.session_proxy(None).relay(json.dumps(call).encode()))
        self.assertEqual((unbound["error"]["code"], unbound["error"]["message"]), (callers.REFUSED, callers.UNBOUND_CALL))
        unsigned = json.loads(self.call("POST", "/mcp", json.dumps(call).encode(), {"Host": self.host, "Content-Type": "application/json"})[2])
        self.assertEqual((unsigned["error"]["code"], unsigned["error"]["message"]), (callers.REFUSED, callers.UNSIGNED_CALL))
        self.assertEqual(self.stored(decision_id), before)

    def test_a_card_of_the_same_name_that_came_through_another_door_stays(self):
        hub = self.httpd.hub
        for door, value in (("hooked", True), ("lane", "a lane"), ("principal", "f" * 16)):
            with self.subTest(door=door):
                record = hub.decisions.add({"question": "?", "options": QUESTION["options"], "agent": ASKER, "recommended": "", "status": "pending", "choice": None, "decided": None, "created_ts": time.time(), door: value})
                self.assertEqual(self.refusal(self.withdraw(record["id"], REASON, ASKER)), takingback.FOREIGN.format(record["id"]))
                self.assertEqual(hub.decisions.get(record["id"]), record)

    def test_a_rebound_session_is_pointed_at_exactly_the_cards_it_can_take_back(self):
        hub = self.httpd.hub
        cards = [self.asked(ASKER), self.asked(ASKER.lower())]
        cards.append(hub.decisions.add({"question": "?", "options": QUESTION["options"], "agent": ASKER, "recommended": "", "status": "pending", "choice": None, "decided": None, "created_ts": time.time(), "hooked": True})["id"])
        told = hub.rebound({"agent": ASKER, "fingerprint": "new", "replaces": "old"})
        for decision_id in cards:
            with self.subTest(decision=decision_id):
                line = told[told.index(decision_id):].partition(", decision ")[0]
                self.assertEqual(takingback.TOOL in line, not self.withdraw(decision_id, REASON, ASKER)["isError"], told)

    def test_the_door_of_the_principals_offers_no_take_back(self):
        self.assertNotIn("replaces", principalcalls.DECISION_FIELDS)
        self.assertNotIn(takingback.TOOL, principalcalls.SHARED_TOOLS)

    def test_an_unknown_decision_is_named(self):
        self.assertEqual(self.refusal(self.withdraw("0" * 16, REASON, ASKER)), f"no decision {'0' * 16}")


class TestAnswered(DecisionCase):
    def test_an_answered_and_a_withdrawn_decision_stay_as_they_are(self):
        signer = self.pin()
        answered, taken = self.asked(ASKER), self.asked(ASKER)
        self.assertEqual(self.answer(answered, signer), 202)
        self.drained()
        self.withdraw(taken, REASON, ASKER)
        for decision_id, status in ((answered, "decided"), (taken, "withdrawn")):
            with self.subTest(status=status):
                before = self.stored(decision_id)
                self.assertEqual(self.refusal(self.withdraw(decision_id, "another reason", ASKER)), takingback.SETTLED.format(decision_id, status))
                self.assertEqual(self.stored(decision_id), before)

    def test_an_answer_in_its_undo_window_counts_as_answered_until_it_is_undone(self):
        signer = self.pin()
        decision_id = self.asked(ASKER)
        with unittest.mock.patch.object(self.httpd.hub.batches, "window", lambda: 60):
            self.assertEqual(self.answer(decision_id, signer), 202)
        self.assertEqual(self.refusal(self.withdraw(decision_id, REASON, ASKER)), takingback.UNDER_WAY.format(decision_id))
        self.assertEqual(self.stored(decision_id)["status"], "pending")
        [batch] = self.snapshot()["pending"]
        self.assertEqual(self.post_json(f"/api/inbox/undo/{batch['id']}", {}, self.guard(self.host))[0], 200)
        self.assertFalse(self.withdraw(decision_id, REASON, ASKER)["isError"])

    def test_an_answer_checked_before_a_withdrawal_and_stored_after_it_is_refused(self):
        hub, signer = self.httpd.hub, self.pin()
        decision_id = self.asked(ASKER)
        checked = type(hub).covered

        def late(*args: object) -> dict | None:
            self.assertFalse(self.withdraw(decision_id, REASON, ASKER)["isError"])
            return checked(*args)

        with unittest.mock.patch.object(type(hub), "covered", late):
            self.assertEqual(self.answer(decision_id, signer), 409)
        self.assertEqual((self.stored(decision_id)["status"], hub.batches.batches), ("withdrawn", {}))

    def taken(self, items: list, proof: dict) -> bool:
        return self.approve(items, proof)[0] == 202

    def gone(self, decision_id: str) -> bool:
        return not self.withdraw(decision_id, REASON, ASKER)["isError"]

    def raced(self, gate: threading.Barrier, won: dict, name: str, call: Callable[[], bool]) -> None:
        gate.wait()
        won[name] = call()

    def test_a_withdrawal_and_an_answer_that_race_end_with_exactly_one(self):
        hub, signer = self.httpd.hub, self.pin()
        with unittest.mock.patch.object(hub.batches, "window", lambda: 60):
            for _ in range(8):
                decision_id = self.asked(ASKER)
                items = [self.entry("decision", decision_id, "Merge", "")]
                proof = json.loads(self.proven(items, signer))["proof"]
                gate, won = threading.Barrier(2), {}
                calls = {"answer": functools.partial(self.taken, items, proof), "withdrawal": functools.partial(self.gone, decision_id)}
                threads = [threading.Thread(target=self.raced, args=(gate, won, name, call)) for name, call in calls.items()]
                for thread in threads:
                    thread.start()
                for thread in threads:
                    thread.join(30)
                self.assertEqual(sorted(won.values()), [False, True], won)


class TestReplace(DecisionCase):
    def test_a_new_decision_takes_the_place_of_the_one_it_names(self):
        old = self.asked(ASKER)
        answer = self.ask(ASKER, {"question": "Merge the hub now?", "replaces": old})
        self.assertFalse(answer["isError"], answer)
        new = answer["structuredContent"]["id"]
        self.assertEqual((self.listed(), self.deck()), ([new], [f"decision:{new}"]))
        gone = self.stored(old)
        self.assertEqual((gone["status"], gone["withdrawn_by"], gone["withdrawn_reason"]), ("withdrawn", ASKER, takingback.REPLACED.format(new)))

    def test_neither_a_reader_nor_a_restart_after_any_write_sees_both_or_none(self):
        hub, seen, stored = self.httpd.hub, [], []
        old = self.asked(ASKER)
        write = hub.decisions.write

        def watched(items: dict) -> None:
            write(items)
            stored.append([key for key, record in json.loads(hub.decisions.file.read_text(encoding="utf-8")).items() if record["status"] == "pending"])
            reader = threading.Thread(target=lambda: seen.append([record["id"] for record in hub.decisions.pending()]))
            reader.start()
            reader.join(0.2)

        with unittest.mock.patch.object(hub.decisions, "write", watched):
            new = self.ask(ASKER, {"replaces": old})["structuredContent"]["id"]
        self.settle(lambda: len(seen) == len(stored))
        self.assertEqual((stored, seen), ([[new]], [[new]]))

    def test_a_card_that_cannot_be_taken_back_is_not_replaced_and_nothing_is_asked(self):
        signer = self.pin()
        foreign, answered = self.asked(OTHER), self.asked(ASKER)
        self.assertEqual(self.answer(answered, signer), 202)
        self.drained()
        before = json.loads((self.state / "decisions.json").read_text(encoding="utf-8"))
        for replaced, words in ((foreign, takingback.FOREIGN.format(foreign)), (answered, takingback.SETTLED.format(answered, "decided")), ("0" * 16, f"no decision {'0' * 16}")):
            with self.subTest(words=words):
                self.assertEqual(self.refusal(self.ask(ASKER, {"replaces": replaced})), words)
        self.assertEqual(json.loads((self.state / "decisions.json").read_text(encoding="utf-8")), before)


if __name__ == "__main__":
    unittest.main()
