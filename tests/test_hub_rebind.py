from __future__ import annotations

import copy
import datetime
import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from hub_case import mcp_proxy
from hub_support import PAGE
from kvb_orchestrator import callers
from kvb_orchestrator.errors import ToolError
from kvb_orchestrator.nameholds import NAME_HOLDS, NameHolds
from test_hub_callers import QUESTION, CallerCase, line

MAIN, STAGE = "Main 2.0", "Stage 2.0"
URL = "http://127.0.0.1:1/"


def keys(count: int) -> list[str]:
    return [mcp_proxy.public_text(mcp_proxy.generated()) for _ in range(count)]


def caller_of(key: str) -> dict:
    return {"state": callers.SIGNED, "key": key, "fingerprint": callers.shown(key), "agent": ""}


def gate(desk: callers.CallerDesk) -> tuple[callers.Callers, list[dict]]:
    """Returns:
        (the Callers mixin over desk alone, the hub log entries it adds).
    """
    logged: list[dict] = []
    members = {"caller_desk": desk, "log": SimpleNamespace(add=logged.append), "audit": SimpleNamespace(append=lambda *_: None), "url": lambda _: URL}
    return type("Gate", (callers.Callers,), members)(), logged


class TestRebindDesk(unittest.TestCase):
    def setUp(self):
        self.now = time.time()
        self.desk = callers.CallerDesk(started=int(self.now) - mcp_proxy.WINDOW - 1)

    def asking(self, key: str, name: str, holder: str) -> None:
        self.assertEqual(self.desk.issue(key, self.now), "")
        self.assertEqual(self.desk.ask(key, name, self.now), ("", holder))

    def bound(self, key: str, name: str) -> None:
        self.asking(key, name, "")
        self.assertEqual(self.desk.bind([(key, name, "")], self.now), "")

    def test_caller_bind_for_a_name_another_live_key_holds_answers_pending_with_that_keys_fingerprint_as_replaces(self):
        old, new = keys(2)
        self.bound(old, MAIN)
        self.assertEqual(self.desk.issue(new, self.now), "")
        hub, logged = gate(self.desk)
        for name in (MAIN, "MAIN 2.0"):
            with self.subTest(name=name):
                answered = hub.caller_bind({"agent": name}, caller_of(new))
                self.assertEqual(answered, {"status": "pending", "agent": name, "fingerprint": callers.shown(new), "replaces": callers.shown(old), "url": URL})
        self.assertEqual([entry["ref"] for entry in logged], [{"agent": MAIN, "holder": callers.shown(old), "asker": callers.shown(new)}])

    def test_callers_view_lists_the_pending_rebind_with_agent_fingerprint_and_replaces(self):
        old, new = keys(2)
        self.bound(old, MAIN)
        self.asking(new, MAIN, old)
        view = gate(self.desk)[0].callers_view()
        self.assertEqual([{name: row[name] for name in ("agent", "fingerprint", "replaces")} for row in view["pending"]],
                         [{"agent": MAIN, "fingerprint": callers.shown(new), "replaces": callers.shown(old)}])
        self.assertEqual([row["fingerprint"] for row in view["bound"]], [callers.shown(old)])

    def test_one_bind_call_binds_the_new_key_retires_the_old_one_under_its_lock_and_the_old_keys_next_call_is_refused_as_replaced(self):
        signer = mcp_proxy.generated()
        old, [new] = mcp_proxy.public_text(signer), keys(1)
        self.bound(old, MAIN)
        self.asking(new, MAIN, old)
        retire, retired = self.desk.retire, []

        def watched(key: str) -> None:
            retired.append((key, self.desk.lock.locked()))
            retire(key)

        with mock.patch.object(self.desk, "retire", watched):
            self.assertEqual(self.desk.bind([(new, MAIN, old)], self.now), "")
        self.assertEqual(retired, [(old, True)])
        self.assertEqual((self.desk.holder(MAIN, ""), self.desk.held(old, self.now), self.desk.issue(old, self.now)), (new, None, callers.RETIRED))
        hub = gate(self.desk)[0]
        for method in ("tools/call", "initialize"):
            with self.subTest(method=method):
                body = line(1, method, {})
                headers = {name: [value] for name, value in mcp_proxy.signed_headers(signer, "POST", "/mcp", body, time.time()).items()}
                refused = hub.mcp_caller(("POST", "/mcp", headers, None), body, method)
                self.assertEqual((refused["state"], refused["code"], refused["reason"]), (callers.REFUSED_STATE, callers.NAME_HELD, callers.REPLACED.format(MAIN)))

    def test_a_rebind_whose_replaced_key_was_unbound_before_the_signature_fails_as_stale_binds_nothing_and_lists_as_plain(self):
        old, new = keys(2)
        self.bound(old, MAIN)
        self.asking(new, MAIN, old)
        self.assertEqual([row["key"] for row in self.desk.unbind(callers.shown(old))], [old])
        before = copy.deepcopy(self.desk.keys)
        self.assertEqual(self.desk.bind([(new, MAIN, old)], self.now), callers.STALE)
        self.assertEqual((self.desk.keys, self.desk.listed(self.now, True)), (before, []))
        self.assertEqual([(row["key"], row["replaces"]) for row in self.desk.listed(self.now, False)], [(new, "")])
        self.assertEqual(self.desk.bind([(new, MAIN, "")], self.now), "")

    def test_a_key_that_holds_a_name_gets_bound_once_for_another_and_a_pending_rebind_of_that_name_stays(self):
        main, stage, new = keys(3)
        self.bound(main, MAIN)
        self.bound(stage, STAGE)
        self.asking(new, STAGE, stage)
        hub = gate(self.desk)[0]
        with self.assertRaises(ToolError) as raised:
            hub.caller_bind({"agent": STAGE}, {**caller_of(main), "agent": MAIN})
        self.assertEqual(str(raised.exception), callers.BOUND_ONCE.format(MAIN))
        self.assertEqual([(row["key"], row["asked"], row["replaces"]) for row in self.desk.listed(self.now, False)], [(new, STAGE, stage)])
        self.assertEqual(self.desk.bind([(main, STAGE, stage)], self.now), callers.STALE)
        self.assertEqual(self.desk.bind([(new, STAGE, stage)], self.now), "")
        self.assertEqual({row["agent"]: row["key"] for row in self.desk.listed(self.now, True)}, {MAIN: main, STAGE: new})

    def test_a_replaced_key_stays_refused_as_replaced_past_the_retired_cap_and_a_restart_until_its_binding_would_end(self):
        file = Path(self.enterContext(tempfile.TemporaryDirectory())) / NAME_HOLDS
        self.desk.holds = NameHolds(file)
        old, new = keys(2)
        self.bound(old, MAIN)
        self.asking(new, MAIN, old)
        self.assertEqual(self.desk.bind([(new, MAIN, old)], self.now), "")
        for number in range(callers.RETIRED_LIMIT + 1):
            self.desk.retire(f"spare {number}")
        for desk in (self.desk, callers.CallerDesk(holds=NameHolds(file))):
            self.assertEqual((desk.gone(old), desk.issue(old, self.now)), ((callers.REPLACED.format(MAIN), callers.NAME_HELD), callers.RETIRED))
        ended = callers.CallerDesk(holds=NameHolds(file), clock=lambda: self.now + callers.CALLER_SECONDS + 1)
        self.assertEqual(ended.gone(old), (callers.NOT_ISSUED, callers.UNKNOWN_KEY))

    def test_a_held_reason_lasts_exactly_as_long_as_the_binding_it_ends(self):
        old, new, rejected = keys(3)
        self.bound(old, MAIN)
        self.asking(new, MAIN, old)
        self.assertEqual(self.desk.bind([(new, MAIN, old)], self.now), "")
        self.asking(rejected, MAIN, new)
        self.assertEqual([row["key"] for row in self.desk.unbind(callers.shown(rejected))], [rejected])
        for key, why in ((old, callers.REPLACED.format(MAIN)), (rejected, callers.KEPT.format(MAIN))):
            self.desk.clock = lambda: self.now + callers.CALLER_SECONDS - 1
            self.assertEqual(self.desk.gone(key), (why, callers.NAME_HELD))
            self.desk.clock = lambda: self.now + callers.CALLER_SECONDS + 1
            self.assertEqual(self.desk.gone(key)[1], callers.UNKNOWN_KEY)

    def test_a_malformed_holds_file_loads_as_empty_or_without_its_bad_entries(self):
        file = Path(self.enterContext(tempfile.TemporaryDirectory())) / NAME_HOLDS
        good = {"why": "kept", "until": self.now + 60}
        for text in ('{"a": {"why": "x", "until": 1', "[]", '"text"'):
            file.write_text(text, encoding="utf-8")
            self.assertEqual((text, NameHolds(file).reasons), (text, {}))
        bad = '{"inf": {"why": "x", "until": Infinity}, "nan": {"why": "x", "until": NaN}, "bool": {"why": "x", "until": true}, "good": '
        file.write_text(bad + json.dumps(good) + "}", encoding="utf-8")
        self.assertEqual(NameHolds(file).reasons, {"good": good})


class TestRebindCall(CallerCase):
    def bound_calls(self) -> dict[str, str]:
        return {call[3]: call[-1] for call in self.radio_calls() if call[-1].startswith("bound:")}

    def until(self, proxy: mcp_proxy.Proxy) -> str:
        issued = self.httpd.hub.caller_desk.keys[proxy.public()]["issued"]
        return datetime.datetime.fromtimestamp(issued + callers.CALLER_SECONDS, datetime.UTC).strftime("%Y-%m-%d %H:%M UTC")

    def test_a_proof_over_a_plain_binding_item_never_confirms_a_rebind_of_the_same_key_and_name_nor_the_other_way_round(self):
        signer, hub = self.pin(), self.httpd.hub
        new, old = keys(2)
        plain, rebind = callers.caller_item(new, MAIN, ""), callers.caller_item(new, MAIN, old)
        self.assertEqual(rebind, {**plain, "replaces": callers.shown(old)})
        for signed, other in ((plain, rebind), (rebind, plain)):
            with self.subTest(replaces="replaces" in signed):
                proof = signer.proof(hub.challenge_for([signed])["payload"], self.origin)
                with self.assertRaises(ToolError):
                    hub.operator_proven(proof, other)
                self.assertEqual(hub.operator_proven(proof, signed), proof)

    def test_a_signed_rebind_moves_the_name_and_its_bound_call_names_every_open_review_and_decision_card_of_that_name(self):
        signer = self.pin()
        old = self.asking(MAIN)
        self.assertEqual(self.bind(self.pending(), signer)[0], 200)
        review = self.tool_via(old, "review_request", self.arguments("feat: rebind", "", self.page("bundle.html", PAGE)))["result"]["structuredContent"]["id"]
        made = [self.tool_via(old, "decision_request", {**QUESTION, "question": question})["result"]["structuredContent"]["id"] for question in ("Ship it?", "Wait for CI?")]
        self.httpd.hub.decisions.decide(made[1], {"status": "decided", "choice": "Ship"})
        foreign = self.tool("decision_request", {**QUESTION, "question": "Stage asks?"}, STAGE)["structuredContent"]["id"]
        retired = old.key
        new = self.asking(MAIN)
        rows = self.pending()
        self.assertEqual(rows, [{"agent": MAIN, "fingerprint": self.fingerprint(new), "replaces": self.fingerprint(old)}])
        status, body = self.bind(rows, signer)
        self.assertEqual((status, json.loads(body)), (200, {"bound": rows}))
        said = self.bound_calls()[MAIN]
        self.assertTrue(said.startswith(f"bound: session key {self.fingerprint(new)} acts as {MAIN} until {self.until(new)}; hub tools answer now; "), said)
        for named in (f"review {review} (feat: rebind)", f"decision {made[0]} (Ship it?)", self.fingerprint(old)):
            self.assertIn(named, said)
        for unnamed in (f"decision {made[1]} (", f"decision {foreign} ("):
            self.assertNotIn(unnamed, said)
        sent = line(1, "tools/call", {"name": "review_list", "arguments": {}})
        status, _, answer = self.call("POST", "/mcp", sent, {"Host": self.host, "Content-Type": "application/json", **mcp_proxy.signed_headers(retired, "POST", "/mcp", sent, time.time())})
        self.assertEqual((status, json.loads(answer)["error"]["code"], json.loads(answer)["error"]["message"]), (200, callers.NAME_HELD, callers.REPLACED.format(MAIN)))
        followed = self.tool_via(new, "decision_request", QUESTION)["result"]["structuredContent"]["id"]
        self.assertEqual(self.httpd.hub.decisions.get(followed)["agent"], MAIN)

    def test_an_accept_of_plain_bindings_keeps_their_bound_call_and_leaves_a_waiting_rebind_pending_for_its_own_signature(self):
        signer = self.pin()
        old, gone = self.asking(MAIN), self.asking(STAGE)
        self.assertEqual(self.bind(self.pending(), signer)[0], 200)
        self.tool_via(gone, "decision_request", QUESTION)
        status, _, body = self.post_json(callers.UNBIND_ROUTE, {"fingerprint": self.fingerprint(gone)}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        stage, new = self.asking(STAGE), self.asking(MAIN)
        plain, rebind = [{"agent": STAGE, "fingerprint": self.fingerprint(stage)}], [{"agent": MAIN, "fingerprint": self.fingerprint(new), "replaces": self.fingerprint(old)}]
        self.assertEqual(self.pending(), plain + rebind)
        self.assertEqual(self.post_json(callers.BIND_SIGN, {"bindings": plain + rebind}, self.guard(self.host))[0], 400)
        self.assertEqual(self.bind(plain + rebind, signer, plain)[0], 400)
        self.assertEqual(self.bind(plain, signer)[0], 200)
        self.assertEqual(self.pending(), rebind)
        self.assertEqual(self.bound_calls()[STAGE], f"bound: session key {self.fingerprint(stage)} acts as {STAGE} until {self.until(stage)}; hub tools answer now")
        self.assertIn("result", self.tool_via(old, "review_list", {}))
        self.assertEqual(self.bind(rebind, signer)[0], 200)
        said = self.bound_calls()[MAIN]
        self.assertTrue(said.startswith(f"bound: session key {self.fingerprint(new)} acts as {MAIN} "), said)
        self.assertIn(self.fingerprint(old), said)
        self.assertEqual(self.pending(), [])

    def test_a_replaced_live_session_is_told_so_files_no_counter_rebind_and_asks_again_only_on_its_own_caller_bind(self):
        signer = self.pin()
        old = self.asking(MAIN)
        self.assertEqual(self.bind(self.pending(), signer)[0], 200)
        new = self.asking(MAIN)
        self.assertEqual(self.bind(self.pending(), signer)[0], 200)
        replaced = old.public()
        told = self.tool_via(old, "review_list", {})["error"]
        self.assertEqual((told["code"], told["message"]), (callers.NAME_HELD, callers.REPLACED.format(MAIN)))
        self.assertEqual((old.public(), old.asked, self.pending()), (replaced, "", []))
        stage = self.asking(STAGE)
        self.assertEqual(self.bind(self.pending(), signer)[0], 200)
        bound = {row["agent"]: row["fingerprint"] for row in self.httpd.hub.callers_view()["bound"]}
        self.assertEqual(bound, {MAIN: self.fingerprint(new), STAGE: self.fingerprint(stage)})
        self.assertIn("result", self.tool_via(new, "review_list", {}))
        asked = self.tool_via(old, callers.BIND_TOOL, {"agent": MAIN})["result"]
        self.assertEqual((asked["isError"], asked["structuredContent"]["replaces"]), (False, self.fingerprint(new)))
        self.assertNotEqual(old.public(), replaced)
        self.assertEqual(self.pending(), [{"agent": MAIN, "fingerprint": self.fingerprint(old), "replaces": self.fingerprint(new)}])

    def test_a_rejected_rebind_keeps_the_name_with_the_bound_session_and_the_rejected_one_asks_only_on_its_own_caller_bind(self):
        signer = self.pin()
        old = self.asking(MAIN)
        self.assertEqual(self.bind(self.pending(), signer)[0], 200)
        new = self.asking(MAIN)
        status, _, body = self.post_json(callers.UNBIND_ROUTE, {"fingerprint": self.fingerprint(new)}, self.guard(self.host))
        self.assertEqual((status, json.loads(body)), (200, {"unbound": [MAIN]}))
        rejected = new.public()
        told = self.tool_via(new, "review_list", {})["error"]
        self.assertEqual((told["code"], told["message"]), (callers.NAME_HELD, callers.KEPT.format(MAIN)))
        self.assertEqual((new.public(), new.asked, self.pending()), (rejected, "", []))
        self.assertIn("result", self.tool_via(old, "review_list", {}))

    def test_a_rebind_whose_bound_key_left_lists_as_a_plain_binding_on_the_next_view_and_one_accept_binds_it(self):
        signer = self.pin()
        leaves = {"unbound": lambda old: self.post_json(callers.UNBIND_ROUTE, {"fingerprint": self.fingerprint(old)}, self.guard(self.host)),
                  "expired": lambda old: self.httpd.hub.caller_desk.keys[old.public()].update({"since": time.time() - callers.CALLER_SECONDS - 1})}
        for name, (leave, left) in zip((MAIN, STAGE), leaves.items(), strict=True):
            with self.subTest(leave=leave):
                old = self.asking(name)
                self.assertEqual(self.bind(self.pending(), signer)[0], 200)
                new = self.asking(name)
                stale = self.pending()
                self.assertEqual(stale, [{"agent": name, "fingerprint": self.fingerprint(new), "replaces": self.fingerprint(old)}])
                left(old)
                self.assertEqual(self.pending(), [{"agent": name, "fingerprint": self.fingerprint(new)}])
                self.assertEqual(self.post_json(callers.BIND_SIGN, {"bindings": stale}, self.guard(self.host))[0], 400)
                self.assertEqual(self.bind(self.pending(), signer)[0], 200)
                self.assertIn("result", self.tool_via(new, "review_list", {}))


    def test_after_a_hub_restart_the_replaced_session_asks_for_no_name_and_its_successor_binds_alone(self):
        signer = self.pin()
        old = self.asking(MAIN)
        self.assertEqual(self.bind(self.pending(), signer)[0], 200)
        new = self.asking(MAIN)
        self.assertEqual(self.bind(self.pending(), signer)[0], 200)
        replaced = old.public()
        self.restarted(bind_wait=0)
        told = self.tool_via(old, "review_list", {})["error"]
        self.assertEqual((told["code"], told["message"], old.public(), old.asked), (callers.NAME_HELD, callers.REPLACED.format(MAIN), replaced, ""))
        self.assertEqual(self.tool_via(new, "review_list", {})["error"]["message"], self.unbound(new, MAIN))
        self.assertEqual(self.pending(), [{"agent": MAIN, "fingerprint": self.fingerprint(new)}])
        self.assertEqual(self.bind(self.pending(), signer)[0], 200)
        self.assertIn("result", self.tool_via(new, "review_list", {}))

    def test_two_plain_asks_of_one_name_sign_apart_from_the_rest_and_each_shows_when_it_asked(self):
        signer = self.pin()
        first, second, stage = self.asking(MAIN), self.asking(MAIN), self.asking(STAGE)
        view = self.httpd.hub.callers_view()["pending"]
        self.assertEqual({row["fingerprint"]: row.get("contested") for row in view},
                         {self.fingerprint(first): view[0]["asked"], self.fingerprint(second): view[1]["asked"], self.fingerprint(stage): None})
        rows = self.pending()
        mains, staged = rows[:2], rows[2:]
        self.assertEqual(self.post_json(callers.BIND_SIGN, {"bindings": rows}, self.guard(self.host))[0], 400)
        self.assertEqual(self.post_json(callers.BIND_SIGN, {"bindings": mains}, self.guard(self.host))[0], 400)
        self.assertEqual(self.post_json(callers.BIND_SIGN, {"bindings": [mains[0], *staged]}, self.guard(self.host))[0], 400)
        self.assertEqual(self.bind(staged, signer)[0], 200)
        self.assertEqual(self.bind(mains[1:], signer)[0], 200)
        self.assertEqual(self.pending(), [{**mains[0], "replaces": mains[1]["fingerprint"]}])

    def test_a_rejected_plain_ask_asks_again_with_a_new_key_on_its_own(self):
        stage = self.asking(STAGE)
        rejected = stage.public()
        status, _, body = self.post_json(callers.UNBIND_ROUTE, {"fingerprint": self.fingerprint(stage)}, self.guard(self.host))
        self.assertEqual((status, json.loads(body)), (200, {"unbound": [STAGE]}))
        told = self.tool_via(stage, "review_list", {})["error"]
        self.assertEqual((told["code"], told["message"]), (callers.REFUSED, self.unbound(stage, STAGE)))
        self.assertNotEqual(stage.public(), rejected)
        self.assertEqual((stage.asked, self.pending()), (STAGE, [{"agent": STAGE, "fingerprint": self.fingerprint(stage)}]))

    def test_a_proof_that_covers_a_rebind_beside_another_item_never_confirms_it(self):
        signer, hub = self.pin(), self.httpd.hub
        old = self.asking(MAIN)
        self.assertEqual(self.bind(self.pending(), signer)[0], 200)
        new, stage = self.asking(MAIN), self.asking(STAGE)
        rebind = [{"agent": MAIN, "fingerprint": self.fingerprint(new), "replaces": self.fingerprint(old)}]
        both = [callers.caller_item(new.public(), MAIN, old.public()), callers.caller_item(stage.public(), STAGE, "")]
        proof = signer.proof(hub.challenge_for(both)["payload"], self.origin)
        status, _, body = self.post_json(callers.BIND_ROUTE, {"bindings": rebind, "proof": proof}, self.guard(self.host))
        self.assertEqual((status, body.decode().strip()), (400, callers.ALONE))
        self.assertEqual(self.bind(rebind, signer)[0], 200)


if __name__ == "__main__":
    unittest.main()
