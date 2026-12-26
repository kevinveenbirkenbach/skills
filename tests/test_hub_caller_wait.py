from __future__ import annotations

import functools
import threading
import time
import unittest

from hub_case import mcp_proxy
from kvb_orchestrator import callers, callerwait


class TestCallerWait(unittest.TestCase):
    def keys(self, count: int) -> list[str]:
        return [mcp_proxy.public_text(mcp_proxy.generated()) for _ in range(count)]

    def waiting(self, pause) -> tuple[callers.Callers, dict, list[float]]:
        """Args:
            pause: what the desk runs per wait, after the fake clock moved on by the seconds asked.

        Returns:
            A caller gate over a desk whose clock only moves while a call waits, the signed caller of a key that asks
            for Main 2.0, and the clock.
        """
        clock = [1000.0]

        def moved(condition, seconds):
            clock[0] += seconds
            pause(desk, held)

        desk = callers.CallerDesk(clock=lambda: clock[0], pause=moved)
        [held] = self.keys(1)
        desk.issue(held, clock[0])
        desk.ask(held, "Main 2.0", clock[0])
        gate = type("Gate", (callers.Callers,), {"caller_desk": desk})()
        return gate, {"state": callers.SIGNED, "key": held, "fingerprint": callers.shown(held), "agent": ""}, clock

    def test_a_call_still_unbound_after_ten_minutes_fails_naming_the_missing_binding(self):
        gate, caller, clock = self.waiting(lambda desk, held: None)
        with self.assertRaises(callers.RpcError) as raised:
            gate.caller_gate(caller, "tools/call", {"name": "review_list", "arguments": {}})
        self.assertEqual((raised.exception.code, str(raised.exception)), (callers.REFUSED, callerwait.unbound_waited(caller["fingerprint"], "Main 2.0")))
        self.assertIn(caller["fingerprint"], str(raised.exception))
        self.assertEqual((clock[0], gate.caller_desk.waiters, caller["agent"]), (1000.0 + callerwait.BIND_WAIT, [], ""))

    def test_a_waiting_call_runs_as_the_name_the_operator_signed_and_keeps_the_name_check(self):
        def signed(desk, held):
            desk.keys[held].update({"agent": "Main 2.0", "since": 1.0, "asked": ""})

        gate, caller, clock = self.waiting(signed)
        self.assertEqual(gate.caller_gate(caller, "tools/call", {"name": "decision_request", "arguments": {}})["arguments"], {"agent": "Main 2.0"})
        self.assertEqual((caller["agent"], clock[0]), ("Main 2.0", 1000.0 + callerwait.BIND_WAIT))
        posing, poser, _ = self.waiting(signed)
        with self.assertRaises(callers.RpcError) as raised:
            posing.caller_gate(poser, "tools/call", {"name": "decision_request", "arguments": {"agent": "Stage 2.0"}})
        self.assertEqual(str(raised.exception), callers.MISMATCH.format("agent", "Stage 2.0", "Main 2.0"))

    def test_a_call_whose_caller_hangs_up_never_runs_not_even_once_its_binding_is_signed(self):
        def signed(desk, held):
            desk.keys[held].update({"agent": "Main 2.0", "since": 1.0, "asked": ""})

        for name, pause in (("unbound", lambda desk, held: None), ("bound", signed)):
            with self.subTest(case=name):
                gate, caller, clock = self.waiting(pause)
                checks = iter([True, False])
                caller["alive"] = functools.partial(next, checks)
                with self.assertRaises(callers.RpcError) as raised:
                    gate.caller_gate(caller, "tools/call", {"name": "decision_request", "arguments": {}})
                self.assertEqual((str(raised.exception), caller["agent"], clock[0]), (callerwait.LEFT, "", 1000.0 + callerwait.ALIVE_EVERY))

    def test_a_caller_still_connected_runs_once_bound(self):
        def signed(desk, held):
            desk.keys[held].update({"agent": "Main 2.0", "since": 1.0, "asked": ""})

        gate, caller, clock = self.waiting(signed)
        caller["alive"] = lambda: True
        self.assertEqual(gate.caller_gate(caller, "tools/call", {"name": "decision_request", "arguments": {}})["arguments"], {"agent": "Main 2.0"})
        self.assertEqual(clock[0], 1000.0 + callerwait.ALIVE_EVERY)

    def threads(self, desk: callers.CallerDesk, names: list[str]) -> tuple[list[str], dict[str, tuple[str, str]]]:
        """Returns:
            A new key per name, each asking for it and waiting in its own thread
            in that order, and what each wait returned by key once it ends.
        """
        held = self.keys(len(names))
        ended: dict[str, tuple[str, str]] = {}
        for one, name in zip(held, names, strict=True):
            desk.issue(one, time.time())
            desk.ask(one, name, time.time())
            before = len(desk.waiters)
            threading.Thread(target=self.awaited, args=(desk, ended, one), daemon=True).start()
            until = time.monotonic() + 5
            while len(desk.waiters) <= before and one not in ended and time.monotonic() < until:
                time.sleep(0.01)
        return held, ended

    def awaited(self, desk: callers.CallerDesk, ended: dict, held: str) -> None:
        ended[held] = desk.await_bound(held)

    def ended(self, ended: dict, keys: list[str]) -> None:
        until = time.monotonic() + 5
        while not all(one in ended for one in keys) and time.monotonic() < until:
            time.sleep(0.01)

    def test_a_newer_call_asking_the_same_name_takes_the_older_ones_place(self):
        desk = callers.CallerDesk(bind_wait=30)
        (old, new), ended = self.threads(desk, ["Main 2.0", "main 2.0"])
        self.ended(ended, [old])
        self.assertEqual(ended[old], ("", callerwait.SUPERSEDED.format("main 2.0")))
        self.assertEqual([ticket["key"] for ticket in desk.waiters], [new])

    def held_name(self, desk: callers.CallerDesk) -> str:
        [old] = self.keys(1)
        desk.issue(old, time.time())
        desk.ask(old, "Main 2.0", time.time())
        self.assertEqual(desk.bind([(old, "Main 2.0", "")], time.time()), "")
        return old

    def test_a_call_asking_for_a_bound_name_runs_once_its_own_rebind_is_signed_and_the_replaced_key_is_told_so(self):
        desk = callers.CallerDesk(bind_wait=30)
        old = self.held_name(desk)
        [new], ended = self.threads(desk, ["Main 2.0"])
        self.assertEqual(desk.bind([(new, "Main 2.0", "")], time.time()), callers.STALE)
        self.assertEqual(([ticket["key"] for ticket in desk.waiters], ended), ([new], {}))
        self.assertEqual(desk.bind([(new, "Main 2.0", old)], time.time()), "")
        self.ended(ended, [new])
        self.assertEqual((ended[new], desk.gone(old)), (("Main 2.0", ""), (callers.REPLACED.format("Main 2.0"), callers.NAME_HELD)))

    def test_a_call_waiting_on_a_rebind_whose_holder_was_unbound_waits_on_and_one_plain_binding_runs_it(self):
        desk = callers.CallerDesk(bind_wait=30)
        old = self.held_name(desk)
        [new], ended = self.threads(desk, ["Main 2.0"])
        self.assertEqual([row["key"] for row in desk.unbind(callers.shown(old))], [old])
        self.assertEqual([(row["key"], row["replaces"]) for row in desk.listed(time.time(), False)], [(new, "")])
        self.assertEqual(desk.bind([(new, "Main 2.0", old)], time.time()), callers.STALE)
        self.assertEqual(([ticket["key"] for ticket in desk.waiters], ended), ([new], {}))
        self.assertEqual(desk.bind([(new, "Main 2.0", "")], time.time()), "")
        self.ended(ended, [new])
        self.assertEqual((ended[new], desk.gone(old)), (("Main 2.0", ""), (callers.RETIRED, callers.UNKNOWN_KEY)))

    def test_junk_names_past_the_cap_crowd_out_the_oldest_wait_never_a_newer_real_one(self):
        desk = callers.CallerDesk(bind_wait=30)
        junk, ended = self.threads(desk, [f"Junk {number}" for number in range(callerwait.WAITERS_LIMIT)])
        [real], real_ended = self.threads(desk, ["Main 2.0"])
        self.ended(ended, junk[:1])
        self.assertEqual((ended.get(junk[0]), real_ended), (("", callerwait.CROWDED), {}))
        self.assertEqual(len(desk.waiters), callerwait.WAITERS_LIMIT)
        self.assertIn(real, [ticket["key"] for ticket in desk.waiters])
        self.assertEqual(desk.bind([(real, "Main 2.0", "")], time.time()), "")
        self.ended(real_ended, [real])
        self.assertEqual(real_ended[real], ("Main 2.0", ""))

    def test_a_cancel_of_the_waiting_request_ends_its_wait_and_another_id_does_not(self):
        desk = callers.CallerDesk(bind_wait=30)
        [held] = self.keys(1)
        desk.issue(held, time.time())
        desk.ask(held, "Main 2.0", time.time())
        ended: list[tuple[str, str]] = []
        threading.Thread(target=lambda: ended.append(desk.await_bound(held, 7)), daemon=True).start()
        until = time.monotonic() + 5
        while not desk.waiters and time.monotonic() < until:
            time.sleep(0.01)
        desk.cancel(held, 8)
        self.assertEqual((len(desk.waiters), ended), (1, []))
        desk.cancel(held, 7)
        until = time.monotonic() + 5
        while not ended and time.monotonic() < until:
            time.sleep(0.01)
        self.assertEqual(ended, [("", callerwait.LEFT)])

    def test_an_expired_key_ends_its_wait_at_once(self):
        desk = callers.CallerDesk(bind_wait=30)
        [held] = self.keys(1)
        desk.issue(held, time.time())
        desk.ask(held, "Main 2.0", time.time())
        ended: list[tuple[str, str]] = []
        threading.Thread(target=lambda: ended.append(desk.await_bound(held)), daemon=True).start()
        until = time.monotonic() + 5
        while not desk.waiters and time.monotonic() < until:
            time.sleep(0.01)
        started = time.monotonic()
        desk.held(held, time.time() + callers.CALLER_SECONDS + 1)
        while not ended and time.monotonic() - started < 5:
            time.sleep(0.01)
        self.assertEqual(ended[0][0], "")
        self.assertLess(time.monotonic() - started, callerwait.ALIVE_EVERY)

    def test_negative_control_a_key_that_asked_for_no_name_is_refused_at_once(self):
        gate, caller, clock = self.waiting(lambda desk, held: self.fail("waited"))
        gate.caller_desk.keys[caller["key"]]["asked"] = ""
        with self.assertRaises(callers.RpcError) as raised:
            gate.caller_gate(caller, "tools/call", {"name": "review_list", "arguments": {}})
        self.assertEqual((str(raised.exception), clock[0]), (callers.UNBOUND_CALL, 1000.0))


if __name__ == "__main__":
    unittest.main()
