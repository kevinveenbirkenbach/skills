from __future__ import annotations

import json
import shutil
import sys
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_match_never_missing_e2e as missing
import test_match_swipe_e2e as swiped
from hub_case import HubCase
from kvb_orchestrator import callers

CHROMIUM = "chromium"
OUT = base.OUT / "bind-cards-385-shots"
AGENTS = ("Main 2.0", "Stage 2.0", "Skills 2.0")
VIEWPORTS = ((1366, 768), (390, 844))
WATCH = """() => {
  window.e2eAsserts = 0;
  window.e2eSent = [];
  const get = navigator.credentials.get.bind(navigator.credentials);
  navigator.credentials.get = (options) => {
    window.e2eAsserts += 1;
    return get(options);
  };
  const real = window.fetch.bind(window);
  window.fetch = (input, options) => {
    const url = String(input && input.url ? input.url : input);
    if (url.startsWith("/api/callers")) {
      window.e2eSent.push([url, options && options.body ? String(options.body) : ""]);
    }
    return real(input, options);
  };
}"""
BIND = """
  const card = () => document.querySelector("#main .match-deck > .match-card.front");
  const front = () => (card() ? card().dataset.card : null);
  const order = () => all("#main .match-deck-token").filter((node) => Number(node.dataset.turn) >= 0).sort((a, b) => Number(a.dataset.turn) - Number(b.dataset.turn)).map((node) => node.dataset.card);
  const binds = () => order().filter((id) => id.startsWith("bind:"));
  const key = (value) => document.body.dispatchEvent(new KeyboardEvent("keydown", {key: value, bubbles: true}));
  const sent = (path) => window.e2eSent.filter(([url]) => url === path).map(([, body]) => JSON.parse(body));
  const mono = () => {
    const probe = document.body.appendChild(Object.assign(document.createElement("span"), {style: "font-family: var(--mono)"}));
    const family = getComputedStyle(probe).fontFamily;
    probe.remove();
    return family;
  };
  const look = () => {
    const head = card().querySelector(".match-head");
    const agent = head.querySelector(".match-agent");
    const shown = card().querySelector(".match-bind-key");
    const title = head.querySelector(".match-title").getBoundingClientRect();
    return {front: front(), order: order(), kind: text(head.querySelector(".match-kind-name")), agent: agent ? text(agent.querySelector(".match-name")) : null, avatar: Boolean(agent) && agent.children.length > 1,
      key: shown ? text(shown) : null, large: shown ? parseFloat(getComputedStyle(shown).fontSize) > parseFloat(getComputedStyle(document.body).fontSize) : false, mono: shown ? getComputedStyle(shown).fontFamily === mono() : false,
      waiting: (card().querySelector(".match-bind-signs") || {dataset: {}}).dataset.waiting || null, others: Array.from(card().querySelectorAll(".match-bind-others code")).map(text), banner: Boolean(document.querySelector(".match-bindings")),
      age: Boolean(head.querySelector(".match-age")), audit: Boolean(card().querySelector(".match-audit")),
      point: {x: Math.round(title.left + title.width / 2), y: Math.round(title.top + title.height / 2), width: card().getBoundingClientRect().width}, wide: document.documentElement.scrollWidth > innerWidth + 1};
  };
"""
LOOK = """(async () => {@HELPERS@@BIND@
  if (!(await until(() => binds().length === @COUNT@ && (front() || "").startsWith("bind:") && card().querySelector(".match-head .match-title"), 15000))) {
    return {error: text(document.getElementById("main")).slice(0, 400), order: order()};
  }
  await rest();
  return look();
})()"""
REJECT = """(async () => {@HELPERS@@BIND@
  const left = await until(() => binds().length === @COUNT@ && binds(), 10000);
  await rest();
  return {binds: left || binds(), order: order(), unbinds: sent("/api/callers/unbind"), asserts: window.e2eAsserts};
})()"""
ACCEPT = """(async () => {@HELPERS@@BIND@
  const before = binds();
  key("d");
  const gone = await until(() => !binds().length, 20000);
  await until(() => front(), 5000);
  await rest();
  return {before, gone: gone !== null, order: order(), front: front(), asserts: window.e2eAsserts, challenges: sent("/api/callers/bind/sign").length,
    bound: sent("/api/callers/bind").map((body) => body.bindings.map((row) => row.fingerprint).sort())};
})()"""
AGAIN = """(async () => {@HELPERS@@BIND@
  if (!(await until(() => binds().length === 1 && (front() || "").startsWith("bind:") && card().querySelector(".match-bind-key"), 30000))) {
    return {error: text(document.getElementById("main")).slice(0, 400), order: order()};
  }
  await rest();
  return look();
})()"""


def probe(template: str, count: int) -> str:
    return template.replace("@HELPERS@", base.HELPERS).replace("@BIND@", BIND).replace("@COUNT@", str(count))


@unittest.skipUnless(shutil.which(CHROMIUM), "no Chromium")
class TestMatchBindCards(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    proxy = missing.TestMatchNeverMissing.proxy
    relayed = missing.TestMatchNeverMissing.relayed
    asking = missing.TestMatchNeverMissing.asking
    decision = missing.TestMatchNeverMissing.decision

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.claim("s1", "Skills session")
        self.waiting = self.decision("Still waits behind the bindings?")
        self.keys = {name: callers.shown(self.asking(name).public()) for name in AGENTS}

    def step(self, size: tuple[int, int], query: str | None, probed: str, shot: str | None) -> dict:
        width, height = size
        url = f"http://localhost:{self.port}/?{query}#tasks/match" if query else None
        return {"width": width, "height": height, "url": url, "probe": probed, "shot": str(OUT / f"chromium-{width}-{shot}.png") if shot else None}

    def assert_looks(self, found: dict, count: int, keys: dict[str, str]) -> None:
        """Args:
            found: look() of the deck.
            count: how many Bind cards it deals.
            keys: the fingerprint of each waiting session by agent name.
        """
        self.assertNotIn("error", found, found)
        self.assertTrue(all(one.startswith("bind:") for one in found["order"][:count]), found)
        self.assertEqual(found["order"][count:], [self.waiting], found)
        self.assertEqual(found["kind"], "Bind", found)
        self.assertEqual(keys.get(found["agent"]), found["key"], found)
        self.assertEqual((found["avatar"], found["large"], found["mono"], found["banner"], found["wide"]), (True, True, True, False, False), found)
        self.assertEqual((found["age"], found["audit"]), (False, False), found)
        self.assertEqual(found["waiting"], str(count), found)
        self.assertEqual(sorted(found["others"]), sorted(key for name, key in keys.items() if name != found["agent"]), found)

    def test_chromium_deals_each_waiting_session_as_a_bind_card_ahead_of_the_deck_without_a_banner(self):
        data = self.drive([self.step(size, f"385-bind-{size[0]}", probe(LOOK, len(AGENTS)), "bind-front") for size in VIEWPORTS], None)
        (OUT / "chromium-bind-front.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for found, size in zip(data["results"], VIEWPORTS, strict=True):
            with self.subTest(width=size[0]):
                self.assert_looks(found, len(AGENTS), self.keys)
        self.assertEqual(sorted(row["fingerprint"] for row in self.httpd.hub.callers_view()["pending"]), sorted(self.keys.values()))

    def test_chromium_reject_unbinds_one_key_accept_signs_the_rest_with_one_passkey_and_a_new_key_is_a_new_card(self):
        size = VIEWPORTS[0]
        data = self.drive([self.step(size, "385-bind-measure", probe(LOOK, len(AGENTS)), None)], None)
        [measured] = data["results"]
        self.assert_looks(measured, len(AGENTS), self.keys)
        rejected = measured["agent"]
        asked: list[str] = []
        steps = [
            self.step(size, "385-bind-swipe", probe(LOOK, len(AGENTS)), None),
            {**self.step(size, None, probe(REJECT, len(AGENTS) - 1), None), "drag": swiped.sideways(measured["point"], size[0], -1)},
            self.step(size, None, probe(ACCEPT, 0), "bind-accepted"),
            self.step(size, None, probe(AGAIN, 1), "bind-asks-again"),
        ]
        accepted = Path(steps[2]["shot"])
        accepted.unlink(missing_ok=True)
        thread = threading.Thread(target=self.ask_after_signing, args=(rejected, accepted, asked), daemon=True)
        thread.start()
        data = self.drive(steps, self.authenticator(), init=WATCH)
        thread.join(5)
        (OUT / "chromium-bind-verdicts.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        start, reject, accept, again = data["results"]
        self.assertEqual(start["agent"], rejected, start)
        kept = sorted(fingerprint for name, fingerprint in self.keys.items() if name != rejected)
        self.assertEqual((reject["unbinds"], reject["asserts"]), ([{"fingerprint": self.keys[rejected]}], 0), reject)
        self.assertNotIn(start["front"], reject["binds"], reject)
        self.assertEqual(len(reject["binds"]), len(AGENTS) - 1, reject)
        self.assertEqual((accept["gone"], accept["asserts"], accept["challenges"], accept["bound"]), (True, 1, 1, [kept]), accept)
        self.assertEqual(accept["front"], self.waiting, accept)
        bound = {row["fingerprint"] for row in self.httpd.hub.callers_view()["bound"]}
        self.assertEqual(bound & set(self.keys.values()), set(kept))
        self.assertEqual(len(asked), 1, asked)
        self.assert_looks(again, 1, {rejected: asked[0]})
        self.assertNotIn(asked[0], self.keys.values())

    def ask_after_signing(self, name: str, accepted: Path, asked: list[str]) -> None:
        """Args:
            name: the agent whose key the operator rejected.
            accepted: the picture the browser takes once it read the deck
                without any Bind card, after the other sessions are bound.
            asked: gets the fingerprint of the new key that agent asks with
                from then on, so the new card never hides that deck.
        """
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline and not accepted.is_file():
            time.sleep(0.2)
        if time.monotonic() < deadline:
            asked.append(callers.shown(self.asking(name).public()))


if __name__ == "__main__":
    unittest.main()
