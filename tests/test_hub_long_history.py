from __future__ import annotations

import functools
import time
from collections.abc import Callable, Iterator
from unittest import main, mock

from _hub_history import Size, write_history
from hub_case import HubCase
from kvb_orchestrator.ledger import Ledger, Shelf

EACH = 2000
LONG = Size(jobs=EACH, reviews=EACH, asks=EACH, stale=EACH // 3, decisions=EACH, messages=EACH, news=300, history=300, tasks=100, live=3, output=60)
ASKED = ("/api/state", "/api/match", "/api/events", "/api/flow", "/api/match/closed", "/")
QUIET, CHANGED = 3, 6


def walked(rows: list[dict], walks: list[int]) -> list[dict]:
    """Args:
        rows: a stored list of any list type.
        walks: gets the length of the list each time somebody walks through it.
    """
    class Walked(type(rows)):
        def __iter__(self) -> Iterator[dict]:
            walks.append(len(self))
            return super().__iter__()

    return Walked(rows)


class TestLongHistory(HubCase):
    def new_hub(self) -> object:
        write_history(LONG, self.state, self.council, time.time())
        self.walks: list[int] = []
        put, listed = Shelf.__init__, Ledger.listed

        def shelved(shelf: Shelf, items: dict[str, dict]) -> None:
            put(shelf, items)
            shelf.rows = walked(shelf.rows, self.walks)

        for owner, name, function in ((Shelf, "__init__", shelved), (Ledger, "listed", lambda ledger: walked(listed(ledger), self.walks))):
            patched = mock.patch.object(owner, name, function)
            patched.start()
            self.addCleanup(patched.stop)
        return super().new_hub()

    def passes(self, change: Callable[[], object]) -> dict[str, int]:
        """Args:
            change: runs before each answer.

        Returns:
            Per path of ASKED how often its answer walked through one of the
            five long lists, a copy of one included.
        """
        found = {}
        for path in ASKED:
            change()
            self.walks.clear()
            self.assertEqual(self.get(path)[0], 200, path)
            found[path] = sum(length >= EACH for length in self.walks)
        return found

    def test_an_answer_walks_through_no_stored_list_twice(self):
        self.assertGreaterEqual(LONG.stored(), 10000)
        self.passes(lambda: None)
        for path, passes in self.passes(lambda: None).items():
            with self.subTest(path=path):
                self.assertLessEqual(passes, QUIET)

    def test_a_change_of_one_record_costs_the_next_answer_a_few_passes(self):
        hub = self.httpd.hub
        self.passes(lambda: None)
        for ledger in (hub.jobs, hub.asks, hub.decisions, hub.reviews, hub.messages):
            ident = ledger.listed()[-1]["id"]
            for path, passes in self.passes(functools.partial(ledger.change, ident, {"told": True})).items():
                with self.subTest(changed=ledger.file.name, path=path):
                    self.assertLessEqual(passes, CHANGED)


if __name__ == "__main__":
    main()
