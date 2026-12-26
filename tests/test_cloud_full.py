from __future__ import annotations

import sys
import unittest
from datetime import UTC, datetime, timedelta

from hub_support import HUB

sys.path.insert(0, str(HUB / "client"))
import cloudfull

START = datetime(2026, 12, 23, 12, tzinfo=UTC)
NOW = START.timestamp()
WEEK = 7 * 86400


def stamp(days: float) -> str:
    return (START + timedelta(days=days)).isoformat()


def account(week: float, **changed: object) -> dict:
    """Args:
        changed: days, the days until its week ends; any other field.
    """
    days = changed.pop("days", 2)
    return {"label": "account-1", "use": {"week": week, "resets": stamp(days), "measured": stamp(-0.01)}, **changed}


def agent(topic: str, **changed: str) -> dict:
    return {"topic": topic, "account": "account-1", "state": "working", **changed}


def asked(requests: list[dict]) -> list[str]:
    return [request["topic"] for request in requests]


class WhoIsAsked(unittest.TestCase):
    def test_the_request_starts_at_eighty_percent(self) -> None:
        for week, wanted in ((79, []), (79.9, []), (80, ["a"]), (100, ["a"])):
            with self.subTest(week=week):
                self.assertEqual(asked(cloudfull.due([account(week)], [agent("a")], {}, NOW)[0]), wanted)

    def test_only_agents_at_work_of_the_full_account_are_asked(self) -> None:
        accounts = [account(85), account(10, label="account-2")]
        agents = [agent("a"), agent("b", state="waiting"), agent("c", account="account-2"), *(agent(state, state=state) for state in ("done", "stopped", "handed-over", "failed", "wrong-user"))]
        self.assertEqual(asked(cloudfull.due(accounts, agents, {}, NOW)[0]), ["a", "b"])

    def test_an_account_without_a_measurement_of_this_week_is_named_and_not_asked(self) -> None:
        for unknown in ({"label": "account-1", "use": None}, account(95, days=-1)):
            with self.subTest(use=unknown["use"]):
                requests, ledger, reasons = cloudfull.due([unknown], [agent("a")], {}, NOW)
                self.assertEqual((requests, ledger, len(reasons)), ([], {}, 1))
                self.assertTrue(reasons[0].startswith("account-1: "))


class OnceAWeek(unittest.TestCase):
    def test_a_second_run_asks_only_the_agent_that_came_later(self) -> None:
        first, ledger, _ = cloudfull.due([account(80)], [agent("a")], {}, NOW)
        again, ledger, _ = cloudfull.due([account(90)], [agent("a")], ledger, NOW + 60)
        later, ledger, _ = cloudfull.due([account(91)], [agent("a"), agent("b")], ledger, NOW + 120)
        last, _, _ = cloudfull.due([account(92)], [agent("a"), agent("b")], ledger, NOW + 180)
        self.assertEqual([asked(first), asked(again), asked(later), asked(last)], [["a"], [], ["b"], []])

    def test_a_measurement_with_a_slightly_other_end_is_the_same_week(self) -> None:
        _, ledger, _ = cloudfull.due([account(80)], [agent("a")], {}, NOW)
        self.assertEqual(cloudfull.due([account(81, days=2.01)], [agent("a")], ledger, NOW + 60)[0], [])

    def test_the_week_is_remembered_while_the_account_is_not_measured(self) -> None:
        _, ledger, _ = cloudfull.due([account(80)], [agent("a")], {}, NOW)
        _, ledger, _ = cloudfull.due([{"label": "account-1", "use": None}], [agent("a")], ledger, NOW + 60)
        self.assertEqual(cloudfull.due([account(82)], [agent("a")], ledger, NOW + 120)[0], [])

    def test_the_next_week_asks_again_and_forgets_the_old_one(self) -> None:
        _, ledger, _ = cloudfull.due([account(80)], [agent("a"), agent("b")], {}, NOW)
        requests, ledger, _ = cloudfull.due([account(80, days=9)], [agent("a")], ledger, NOW + WEEK)
        self.assertEqual((asked(requests), ledger["account-1"]["topics"]), (["a"], ["a"]))

    def test_the_ledger_given_in_is_not_changed(self) -> None:
        _, ledger, _ = cloudfull.due([account(80)], [agent("a")], {}, NOW)
        cloudfull.due([account(80)], [agent("a"), agent("b")], ledger, NOW)
        self.assertEqual(ledger["account-1"]["topics"], ["a"])


if __name__ == "__main__":
    unittest.main()
