from __future__ import annotations

import dataclasses
import hashlib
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
import match_deck_kit as deck_kit
from hub_case import HubCase, mcp_proxy
from hub_support import OPTIONS
from kvb_orchestrator import callers

CHROMIUM = "chromium"
OUT = base.OUT / "hotfix-385-shots"
TASK = "operator/ship"
ROW = f"operator:{TASK}"
MARK = hashlib.sha256(b"never-missing").hexdigest()
STORES = """() => {
  const now = Date.now();
  const key = ([id, hash, added, ...bound]) => `${id}@${hash}@${added ?? ""}${bound.filter((value) => value !== null).map((value) => `#${value}`).join("")}`;
  window.localStorage.setItem("kvb-orchestrator.match-dropped", JSON.stringify(@DROPPED@.map((card) => ({key: key(card), at: now}))));
  window.localStorage.setItem("kvb-orchestrator.match-handed", JSON.stringify(Object.fromEntries(@HANDED@.map((card) => [key(card), {agent: "Skills", at: now, reason: "fix the test"}]))));
}"""
DECK = """
  const eye = () => document.querySelector("#page-hidden .hidden-eye[data-page='match']");
  const deck = () => [...new Set(all("#main .match-deck > .match-card.front, #main .match-deck-dot").map((node) => node.dataset.card))].sort();
  const front = () => (document.querySelector("#main .match-card.front") || {dataset: {}}).dataset.card || null;
  const seen = () => ({eye: eye() ? eye().dataset.state : null, count: eye() ? text(eye().querySelector(".hidden-eye-count")) : null, deck: deck(), front: front()});
"""
HIDDEN = """(async () => {@HELPERS@@DECK@
  if (!(await until(() => eye() && eye().dataset.state === "hidden" && front(), 10000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  return seen();
})()"""
UNHIDE = """(async () => {@HELPERS@@DECK@
  if (!(await until(() => eye() && eye().dataset.state === "hidden" && front(), 10000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  eye().querySelector(".hidden-eye-reset").click();
  await until(() => eye().dataset.state === "shown", 5000);
  await rest();
  return seen();
})()"""
DOWN = """() => {
  const real = window.fetch.bind(window);
  window.fetch = (input, options) => (String(input && input.url ? input.url : input) === "/api/match" && (window.e2eDown || window.location.search.includes("down")) ? Promise.reject(new TypeError("Failed to fetch")) : real(input, options));
}"""
FRESH = """(async () => {@HELPERS@
  const notice = await until(() => document.querySelector("#main .match-stack .empty h2"), 10000);
  await dwell(2500, "the next read of the cards, 2 s later, must leave the words as they are");
  return {title: text(document.querySelector("#main .match-stack .empty h2")), head: text(document.querySelector(".match-unreachable")), stack: text(document.querySelector("#main .match-stack")), shown: Boolean(notice)};
})()"""
LATER = """(async () => {@HELPERS@
  const front = () => (document.querySelector("#main .match-card.front") || {dataset: {}}).dataset.card || null;
  const before = await until(() => front(), 10000);
  window.e2eDown = true;
  const head = await until(() => text(document.querySelector(".match-unreachable")), 25000);
  return {before, head, after: front(), empty: Boolean(document.querySelector("#main .match-stack .empty"))};
})()"""
READS = """() => {
  const real = window.fetch.bind(window);
  const later = window.setTimeout.bind(window);
  Object.assign(window, {e2eReads: 0, e2ePlans: []});
  window.fetch = async (input, options) => {
    const answer = await real(input, options);
    window.e2eReads += String(input && input.url ? input.url : input) === "/api/match" ? 1 : 0;
    return answer;
  };
  window.setTimeout = (task, ms, ...given) => {
    if (typeof task === "function" && task.name === "fetchMatch") {
      window.e2ePlans.push(ms);
    }
    return later(task, ms, ...given);
  };
}"""
BADGE = """(async () => {@HELPERS@@ASK@
  const badge = () => document.querySelector(".badge-pill a.badge:not(.badge-running)");
  const count = () => (badge() && !badge().hidden ? Number(text(badge())) : 0);
  await until(() => document.getElementById("tabs"), 8000);
  await rest();
  const before = count();
  await askOpened("@MARK@");
  const read = window.e2eReads;
  const raised = await until(() => count() > before, 30000);
  return {before, after: count(), reads: raised ? window.e2eReads - read : null, plans: window.e2ePlans, hash: window.location.hash};
})()"""
DIFF = """(async () => {@HELPERS@
  const listed = (await (await fetch("/api/match", {cache: "no-store"})).json()).cards;
  const loads = performance.getEntriesByType("resource").map((entry) => new URL(entry.name).pathname + new URL(entry.name).search);
  const front = (kind) => document.querySelector(`#main .match-card.front[data-card^="${kind}:"]`);
  if (await until(() => front("ask"), 10000)) {
    document.body.dispatchEvent(new KeyboardEvent("keydown", {key: "s", bubbles: true, cancelable: true}));
  }
  const card = await until(() => front("review"), 10000);
  await rest();
  const shown = (performance.getEntriesByType("resource").map((entry) => new URL(entry.name).pathname + new URL(entry.name).search)).filter((path) => path.startsWith("/api/match/diff"));
  return {texts: listed.flatMap((one) => (one.files || []).filter((file) => "patch" in file || "content" in file)).length, loadsBefore: loads.filter((path) => path.startsWith("/api/match/diff")).length,
    diffs: shown, front: card ? card.dataset.card : null, body: card ? text(card).slice(0, 2000) : ""};
})()"""
SIGN = """(async () => {@HELPERS@
  const front = () => document.querySelector("#main .match-deck > .match-card.front");
  const binds = () => [...new Set(all("#main .match-deck > .match-card.front, #main .match-deck-dot").map((node) => node.dataset.card))].filter((id) => id && id.startsWith("bind:")).sort();
  if (!(await until(() => binds().length === 2 && front() && front().querySelector(".match-bind-signs"), 10000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const found = {rows: binds(), leads: front().dataset.kind === "bind", waiting: front().querySelector(".match-bind-signs").dataset.waiting, banner: Boolean(document.querySelector(".match-bindings"))};
  document.querySelector("#main .match-actions .match-accept").click();
  found.gone = Boolean(await until(() => !binds().length, 20000));
  const cards = () => [...new Set(all("#main .match-deck > .match-card.front, #main .match-deck-dot").map((node) => node.dataset.card))].filter((id) => id && id.startsWith("decision:"));
  found.cards = (await until(() => cards().length === 2 && cards(), 20000)) || cards();
  found.toasts = all("#toasts .toast").map(text);
  return found;
})()"""


def step(port: int, query: str, probe: str, shot: str, hash_part: str) -> dict:
    return {"width": 1366, "height": 768, "url": f"http://localhost:{port}/?{query}#{hash_part}", "probe": probe.replace("@HELPERS@", base.HELPERS).replace("@DECK@", DECK).replace("@ASK@", deck_kit.ASK_OPENED).replace("@MARK@", MARK), "shot": str(OUT / f"chromium-1366-{shot}.png")}


@unittest.skipUnless(shutil.which(CHROMIUM), "no Chromium")
class TestMatchNeverMissing(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.claim("s1", "Skills session")

    def decision(self, question: str) -> str:
        made = self.tool("decision_request", {"question": question, "options": OPTIONS, "recommended": "Merge now"})
        self.assertFalse(made["isError"], made)
        return f"decision:{made['structuredContent']['id']}"

    def listed(self) -> dict[str, dict]:
        return {card["id"]: card for card in json.loads(self.call("GET", "/api/match", None, self.client())[2])["cards"]}

    def keyed(self, cards: list[dict]) -> str:
        return json.dumps([[card["id"], card["hash"], card["created_ts"], card.get("need_gb"), card.get("directory")] for card in cards])

    def row(self, present: bool) -> None:
        rows = {TASK: {"title": "echo shipped", "workdir": str(self.outside), "description": "ship it", "check": "done", "roles": {"Skills": "A", "Operator": "R"}}} if present else {}
        self.write_council({"rasci.json": rows})

    def test_chromium_counts_dropped_and_handed_cards_in_the_eye_unhide_shows_them_and_a_readded_row_shows(self):
        dropped, handed, kept = (self.decision(question) for question in ("Dropped?", "Handed back?", "Kept?"))
        self.row(True)
        gone = self.listed()[ROW]
        self.row(False)
        self.assertNotIn(ROW, self.listed())
        self.row(True)
        cards = self.listed()
        self.assertNotEqual(cards[ROW]["created_ts"], gone["created_ts"])
        init = STORES.replace("@DROPPED@", self.keyed([cards[dropped], gone])).replace("@HANDED@", self.keyed([cards[handed]]))
        data = self.drive([step(self.port, "385-eye", HIDDEN, "eye-dropped-handed", "tasks/match"), step(self.port, "385-unhide", UNHIDE, "eye-unhidden", "tasks/match")], None, init=init)
        (OUT / "chromium-eye.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        hidden, unhidden = data["results"]
        self.assertNotIn("error", hidden, hidden)
        self.assertEqual((hidden["eye"], hidden["count"]), ("hidden", "2"), hidden)
        self.assertEqual(hidden["deck"], sorted([kept, ROW]), hidden)
        self.assertEqual((unhidden["eye"], unhidden["count"]), ("shown", "2"), unhidden)
        self.assertEqual(unhidden["deck"], sorted([dropped, handed, kept, ROW]), unhidden)

    def test_chromium_says_the_hub_is_unreachable_on_a_fresh_page_and_keeps_the_deck_once_it_stops_answering(self):
        kept = self.decision("Still there?")
        data = self.drive([step(self.port, "385-down", FRESH, "unreachable-fresh", "tasks/match"), step(self.port, "385-later", LATER, "unreachable-kept", "tasks/match")], None, init=DOWN)
        (OUT / "chromium-unreachable.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        fresh, later = data["results"]
        self.assertTrue(fresh["title"].startswith("Hub unreachable since "), fresh)
        self.assertTrue(fresh["head"].startswith("Hub unreachable since "), fresh)
        self.assertNotIn("No card waits", fresh["stack"])
        self.assertEqual((later["before"], later["after"], later["empty"]), (kept, kept, False), later)
        self.assertTrue(later["head"].startswith("Hub unreachable since "), later)

    def test_chromium_raises_the_tasks_badge_within_two_refresh_intervals_while_another_page_is_open(self):
        self.decision("First?")

        def arrive() -> None:
            self.decision("Arrives while the stream is open?")

        with deck_kit.on_opened_ask(self.httpd.hub, MARK, arrive):
            data = self.drive([step(self.port, "385-badge", BADGE, "badge-off-screen", "stream")], None, init=READS)
        (OUT / "chromium-badge.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        [found] = data["results"]
        refresh = self.httpd.hub.settings.get()["match"]["refresh"]
        self.assertEqual(found["hash"], "#stream", found)
        self.assertEqual(found["after"], found["before"] + 1, found)
        self.assertLessEqual(found["reads"], 2, found)
        self.assertTrue(found["plans"], found)
        self.assertLessEqual(max(found["plans"]), 1000 * refresh, found)

    def test_chromium_signs_every_waiting_binding_after_a_hub_restart_with_one_sign_all_and_the_held_calls_go_through(self):
        signer = self.pin()
        proxies = {name: self.asking(name) for name in ("Main 2.0", "Stage 2.0")}
        self.bound(signer)
        self.httpd.hub = dataclasses.replace(self.httpd.hub, caller_desk=callers.CallerDesk(started=int(time.time()) - mcp_proxy.WINDOW - 1, bind_wait=60))
        answers: dict[str, dict] = {}
        threads = self.holding(proxies, answers)
        self.settle(lambda: len(self.httpd.hub.callers_view()["pending"]) == 2)
        data = self.drive([step(self.port, "385-sign", SIGN, "sign-all-after", "tasks/match")], self.authenticator())
        for thread in threads:
            thread.join(30)
        (OUT / "chromium-sign-all.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        [found] = data["results"]
        self.assertNotIn("error", found, found)
        self.assert_signed(found, proxies, answers)

    def holding(self, proxies: dict[str, mcp_proxy.Proxy], answers: dict[str, dict]) -> list[threading.Thread]:
        """Returns:
            The started threads that each relay a decision_request through
            their proxy, held until its binding is signed; each answer lands
            in answers under its agent name.
        """
        threads = [threading.Thread(target=self.answered, args=(answers, name, proxy), daemon=True) for name, proxy in proxies.items()]
        for thread in threads:
            thread.start()
        return threads

    def answered(self, answers: dict[str, dict], name: str, proxy: mcp_proxy.Proxy) -> None:
        answers[name] = self.relayed(proxy, "decision_request", {"question": f"{name} after the restart?", "options": OPTIONS, "recommended": "Merge now"})

    def assert_signed(self, found: dict, proxies: dict[str, mcp_proxy.Proxy], answers: dict[str, dict]) -> None:
        self.assertEqual(found["rows"], sorted(f"bind:{callers.shown(proxy.public()).replace(' ', '')}" for proxy in proxies.values()), found)
        self.assertEqual((found["leads"], found["waiting"], found["banner"], found["gone"]), (True, "2", False, True), found)
        made = {name: answer["result"]["structuredContent"]["id"] for name, answer in answers.items()}
        self.assertEqual({name: self.httpd.hub.decisions.get(made_id)["agent"] for name, made_id in made.items()}, {name: name for name in proxies})
        self.assertEqual(sorted(found["cards"]), sorted(f"decision:{made_id}" for made_id in made.values()), found)

    def proxy(self) -> mcp_proxy.Proxy:
        def send(url: str, body: bytes, headers: dict) -> tuple[int, dict, bytes]:
            return self.call("POST", "/mcp", body, {"Host": self.host, **headers})

        return mcp_proxy.Proxy(f"http://127.0.0.1:{self.port}/mcp", send=send)

    def relayed(self, proxy: mcp_proxy.Proxy, name: str, arguments: dict) -> dict:
        return json.loads(proxy.relay(json.dumps({"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": name, "arguments": arguments}}).encode()))

    def asking(self, name: str) -> mcp_proxy.Proxy:
        proxy = self.proxy()
        proxy.relay(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}).encode())
        self.assertFalse(self.relayed(proxy, callers.BIND_TOOL, {"agent": name})["result"]["isError"])
        return proxy

    def bound(self, signer: object) -> None:
        rows = [{"agent": row["agent"], "fingerprint": row["fingerprint"]} for row in self.httpd.hub.callers_view()["pending"]]
        status, _, body = self.post_json(callers.BIND_SIGN, {"bindings": rows}, self.guard(self.host))
        self.assertEqual(status, 200, body)
        status, _, body = self.post_json(callers.BIND_ROUTE, {"bindings": rows, "proof": signer.proof(json.loads(body)["payload"], self.origin)}, self.guard(self.host))
        self.assertEqual(status, 200, body)


@unittest.skipUnless(shutil.which(CHROMIUM), "no Chromium")
class TestMatchDiffOnShow(base.OrchestratorE2ECase):
    def test_chromium_lists_cards_without_text_and_loads_the_diff_of_the_card_it_shows(self):
        OUT.mkdir(parents=True, exist_ok=True)
        data = self.drive([step(self.port, "385-diff", DIFF, "diff-on-show", "tasks/match")], None)
        (OUT / "chromium-diff.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        [found] = data["results"]
        self.assertEqual(found["texts"], 0, found)
        self.assertTrue(found["front"], found)
        self.assertIn(f"/api/match/diff?id={found['front'].replace(':', '%3A')}", found["diffs"], found)


if __name__ == "__main__":
    unittest.main()
