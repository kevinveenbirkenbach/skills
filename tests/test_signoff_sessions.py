from __future__ import annotations

import fcntl
import threading
import time
import unittest

from _signoff_case import HEIR, LEAVER, OTHER, SESSIONS, SignOffCase, write_json

OWN_STEPS = (("hand", "task:work/a", "--to", HEIR), ("answer", "loops", "none"), ("check",), ("finish",), ("farewell",))
ONLY_IT = "began this sign-off and only it goes on"


class TestSessions(SignOffCase):
    def test_a_later_agent_of_the_name_signs_off_on_an_order_of_its_own_only(self):
        for state, steps in {"started": (), "finished": ("finish",), "told": ("finish", "farewell")}.items():
            with self.subTest(state=state):
                self.runs(f"s-{state}")
                self.ready()
                for step in steps:
                    self.done(step)
                first = self.written()["order"]
                self.dies()
                self.runs(f"s-after-{state}")
                for step in OWN_STEPS:
                    self.assertIn(ONLY_IT, self.refused(*step))
                (card,) = [row["id"] for row in self.httpd.hub.decisions.rows() if row.get("message") == first]
                self.assertIn("an order counts once: run signoff.py propose", self.unspent(card).stderr)
                self.begun()
                found = self.written()
                self.assertEqual((found["session"], found["spent"][-1], found["owners"], found["answers"]), (f"s-after-{state}", first, {}, {}))
                self.assertNotIn(found["order"], found["spent"])
                self.assertIn("not answered: loops, promises, orders, private", self.refused("check"))
                self.dies()

    def test_only_the_session_that_began_goes_on(self):
        self.ready()
        before = self.written()
        with self.session(OTHER):
            for step in OWN_STEPS:
                with self.subTest(step=step[0]):
                    self.assertIn(ONLY_IT, self.refused(*step))
        write_json(self.home / ".claude" / "sessions" / f"{SESSIONS[LEAVER]}.json", {"sessionId": SESSIONS[LEAVER], "name": f"{OTHER} session"})
        for step in OWN_STEPS:
            with self.subTest(step=step[0], renamed=True):
                self.assertIn(f"only {LEAVER} itself signs off: give the window its name back", self.refused(*step))
        self.assertEqual(self.written(), before)

    def test_no_new_order_while_the_session_that_began_still_runs(self):
        self.ready()
        first = SESSIONS[LEAVER]
        for step in ((), ("finish",)):
            with self.subTest(step=step):
                if step:
                    self.done(*step)
                self.assertIn("has begun already: run signoff.py check", self.refused("propose", "--successor", HEIR))
        self.runs("s-second")
        for step, more in (("propose", ()), ("start", ("--message", "0" * 16, "--answer", "x"))):
            with self.subTest(step=step):
                self.assertIn(f"session {first} of {LEAVER} began a sign-off and still runs", self.refused(step, "--successor", HEIR, *more))

    def test_of_another_runtime_an_office_says_whether_its_session_runs(self):
        self.ready()
        write_json(self.council / "signoff" / "tools.json", {**self.written(), "session": "s-codex", "runtime": "other"})
        office = {"office": "line/codex", "session": "s-codex", "runtime": "other", "name": LEAVER, "since": "2026-12-31T00:00:00+00:00", "work": "x"}
        place = self.council / "line" / "codex" / "claim.json"
        write_json(place, {**office, "beat": time.time()})
        self.assertIn("session s-codex of Tools began a sign-off and still runs", self.refused("propose", "--successor", HEIR))
        write_json(place, {**office, "beat": 0.0})
        self.done("propose", "--successor", HEIR)

    def test_a_step_waits_for_the_one_before_it_and_loses_nothing_of_it(self):
        self.begun()
        folder = self.council / "signoff"
        with (folder / "tools.lock").open("w", encoding="utf-8") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            late = threading.Thread(target=self.step, args=("answer", "loops", "none"))
            late.start()
            late.join(2)
            self.assertTrue(late.is_alive())
            write_json(folder / "tools.json", {**self.written(), "answers": {"promises": "one"}})
        late.join()
        self.assertEqual(self.written()["answers"], {"promises": "one", "loops": "none"})

    def test_a_step_that_waited_too_long_says_that_another_one_still_runs(self):
        self.begun()
        self.altered("no-wait")
        with (self.council / "signoff" / "tools.lock").open("w", encoding="utf-8") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            said = self.refused("answer", "loops", "none")
        self.assertIn("another step of the sign-off of Tools is still running", said)
        self.assertIn("run the same step again, and leave its lock file alone", said)
        self.assertNotIn("repair", said)
        self.done("answer", "loops", "none")

    def test_a_session_its_runtime_names_is_not_passed_by_hand(self):
        self.ready()
        before = self.written()
        with self.session(""):
            for step in OWN_STEPS:
                with self.subTest(step=step[0]):
                    self.assertIn("names it by itself: run the step in that session, without --session", self.refused(*step, "--session", SESSIONS[LEAVER]))
        self.assertEqual(self.written(), before)


if __name__ == "__main__":
    unittest.main()
