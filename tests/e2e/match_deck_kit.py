from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from unittest import mock

WALK = """  const deckKey = (name) => document.body.dispatchEvent(new KeyboardEvent("keydown", {key: name, bubbles: true, cancelable: true}));
  const filePage = () => (card() && card().dataset.focus === "true" ? Number(card().dataset.page) : null);
  const fileMarks = (scope) => all(".match-file[data-hunks] > summary .file-seen", scope);
  const pageSeen = (page) => {
    const mark = card() && card().querySelector(`.match-focus-stream > .match-file[data-page="${page}"] > summary .file-seen`);
    return !mark || mark.dataset.seen === "seen";
  };
  const pageDrawn = () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  const turnTo = async (name, page) => {
    deckKey(name);
    const shown = Boolean(await until(() => filePage() === page && pageSeen(page) && card(), 3000));
    await pageDrawn();
    return shown;
  };
  const seeFiles = async () => {
    if (!card() || !card().querySelector(".match-file")) {
      return [];
    }
    if (filePage() === null) {
      deckKey("e");
      await until(() => filePage() !== null && card(), 3000);
    }
    if (filePage() === null) {
      return [];
    }
    for (let page = filePage(); page > 0; page -= 1) {
      await turnTo("w", page - 1);
    }
    await until(() => pageSeen(0) && card(), 3000);
    await pageDrawn();
    const pages = [filePage()];
    for (let page = 1; page < all(".match-focus-stream > .match-file", card()).length; page += 1) {
      await turnTo("s", page);
      pages.push(filePage());
    }
    deckKey("e");
    await until(() => filePage() === null && fileMarks(card()).every((mark) => mark.dataset.seen === "seen") && card(), 12000);
    return pages;
  };
  const walkCard = async (name) => {
    const id = card() ? card().dataset.card : null;
    await seeFiles();
    deckKey(name);
    return id;
  };
"""
ASK_OPENED = """  const askOpened = (mark) => fetch("/api/match/opened", {method: "POST", headers: {"Content-Type": "application/json", "X-Kvb-Orchestrator": "1"}, body: JSON.stringify({record: [], ask: [mark]})});
"""


@contextmanager
def on_opened_ask(hub: object, mark: str, act: Callable[[], None]) -> Iterator[None]:
    """Args:
        hub: the test's hub (self.httpd.hub).
        mark: a sha256 hex digest the probe asks for through askOpened() (ASK_OPENED).
        act: what runs before the hub answers the ask that holds mark.

    Returns:
        A context in which the hub's match_opened runs act first for that ask.
    """
    answer = type(hub).match_opened

    def asked(own: object, body: bytes, operator: str) -> dict:
        if mark in json.loads(body).get("ask", []):
            act()
        return answer(own, body, operator)

    with mock.patch.object(type(hub), "match_opened", asked):
        yield
