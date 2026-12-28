from __future__ import annotations

import hashlib
import json
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import hub_e2e_rows as rows
import match_deck_kit as deck_kit
from hub_e2e_browser import needs_chromium
from hub_support import iso

CALM = [{"name": "prefers-reduced-motion", "value": "reduce"}]
NEWS = "the gate is green again"
ARRIVE = hashlib.sha256(b"the news of the steady rows").hexdigest()
DAY = 86400
JUMP = 2
MANY = 5000
RADIO = 2600
SPOKEN = 2600
FIRST = "#main .rows-box [data-stop]"
POLLED = """(async () => {@HELPERS@@ASK@
  const box = document.querySelector("#main .rows-box");
  const held = document.activeElement;
  if (!box || !held || !held.matches("#main .rows-box [data-row]")) {
    return {error: `no row holds the focus: ${held ? held.tagName : ""} ${text(document.getElementById("main")).slice(0, 200)}`};
  }
  const key = held.dataset.row;
  const stops = () => all("[data-stop]", box);
  const told = () => stops().some((node) => text(node).includes(@NEWS@));
  const fetched = [];
  const real = window.fetch;
  window.fetch = async (...sent) => {
    const answer = await real(...sent);
    fetched.push([String(sent[0] && sent[0].url ? sent[0].url : sent[0]), answer.status]);
    return answer;
  };
  const polls = (path) => fetched.filter(([url]) => url.includes(path)).length;
  const before = stops();
  const records = [];
  const watch = new MutationObserver((list) => records.push(...list));
  watch.observe(box, {childList: true, subtree: true});
  const early = told();
  const quiet = await until(() => polls("/api/state") >= 2 && (@EVENTS@ === 0 || polls("/api/events") >= @EVENTS@), 30000);
  await rest();
  const rebuilt = records.filter((record) => [...record.addedNodes, ...record.removedNodes].some((node) => node.nodeType === 1 && (node.matches("[data-stop], [data-stops], .rows-body") || node.querySelector("[data-stop]")))).length;
  const after = stops();
  const still = {polled: Boolean(quiet), states: polls("/api/state"), events: polls("/api/events"), unchanged: fetched.filter(([url, status]) => url.includes("/api/events") && status === 304).length,
    rebuilt, same: before.length === after.length && before.every((node, at) => node === after[at]), focused: document.activeElement === held, told: early || told(), rows: before.length};
  watch.disconnect();
  if (!@WAIT@) {
    window.fetch = real;
    return {still};
  }
  await askOpened("@ARRIVE@");
  const arrived = await until(told, 90000);
  await rest();
  window.fetch = real;
  const now = document.activeElement;
  const edge = now ? now.getBoundingClientRect() : null;
  const frame = box.getBoundingClientRect();
  return {still, news: {arrived: Boolean(arrived), key, focused: now ? now.dataset.row || null : null, onRow: Boolean(now) && now.matches("[data-row]"), shown: Boolean(edge) && edge.top >= frame.top - 1 && edge.bottom <= frame.bottom + 1,
    first: stops()[0] === now, rows: stops().length}};
})()"""
HELD = """(async () => {@HELPERS@@ROWS@
  if (!(await until(() => all("#main .rows-box [data-stop]").length > 1, 30000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const more = () => document.querySelector("#main .audit-more:not([hidden])");
  const loaded = () => Number((text(document.querySelector("#main .rows-span")).match(/of (\\d+)/) || [0, 0])[1]);
  for (let left = 80; left > 0 && more() && loaded() < @MANY@; left -= 1) {
    const had = loaded();
    more().click();
    await until(() => loaded() > had, 8000);
  }
  await rest();
  const found = {};
  for (const view of @VIEWS@) {
    if (!(await rowView(view))) {
      return {error: `no view ${view}`};
    }
    await rest();
    const box = rowsBox();
    const span = text(document.querySelector("#main .rows-span"));
    found[view] = {...boxEdges(), loaded: span ? Number(span.match(/of (\\d+)/)[1]) : null, rows: all("[data-row]", box).length, stops: all("[data-stop]", box).length, nodes: all("*", box).length, pager: text(footPager())};
  }
  return found;
})()"""
MOVED = """(async () => {@HELPERS@@ROWS@
  if (!(await until(() => all("#main .rows-box [data-stop]").length > 1, 12000))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  await rest();
  const box = rowsBox();
  const moving = () => document.getAnimations().filter((motion) => motion.playState === "running" && motion.effect && motion.effect.target && (box.contains(motion.effect.target) || motion.effect.target === document.documentElement))
    .map((motion) => `${motion.constructor.name} ${motion.animationName || motion.transitionProperty || ""} ${motion.effect.pseudoElement || motion.effect.target.className}`);
  const acted = async (act) => {
    const seen = new Set();
    const places = () => all("[data-stop]", box).slice(0, 6).map((node) => Math.round(node.getBoundingClientRect().top));
    act();
    const frames = [];
    for (let left = 12; left > 0; left -= 1) {
      await new Promise((resolve) => requestAnimationFrame(resolve));
      moving().forEach((name) => seen.add(name));
      frames.push(places().join(","));
    }
    return {moving: [...seen], places: new Set(frames).size};
  };
  const found = {reduced: matchMedia("(prefers-reduced-motion: reduce)").matches};
  const row = () => all("[data-row]", box)[1];
  found.open = await acted(() => row().querySelector(".row-head").click());
  found.shut = await acted(() => row().querySelector(".row-head").click());
  found.turn = await acted(() => turnOf(footPager(), "Next page").click());
  for (const view of @VIEWS@.slice(1)) {
    found[view] = await acted(() => document.querySelector(`#page-tools .row-switch [data-view="${view}"]`).click());
    found[view].view = rowsBox().dataset.view;
  }
  found.group = await acted(() => document.querySelector('#page-tools .row-switch [data-view="grouped"]').click());
  found.fold = await acted(() => document.querySelector("#main [data-group]").click());
  return found;
})()"""


@needs_chromium
class TestRowsSteady(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        self.now = time.time()

    def driven(self, name: str, label: str, probe: str, more: dict) -> dict:
        route, _ = rows.PAGES[name]
        script = probe.replace("@HELPERS@", base.HELPERS).replace("@ROWS@", rows.ROWS_JS).replace("@VIEWS@", json.dumps(rows.VIEWS))
        step = {"width": 1366, "height": 768, "url": f"http://localhost:{self.port}/?{label}{route}", **more, "probe": script, "shot": self.shot(f"1366-rows-{label}-{name}")}
        data = self.drive([step], None)
        (base.OUT / f"chromium-rows-{label}-{name}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [], data)
        (found,) = data["results"]
        self.assertNotIn("error", found, found)
        return found

    def test_chromium_a_poll_without_news_rebuilds_no_row_and_news_leaves_the_focus_on_its_entry(self):
        for at in range(150):
            self.httpd.hub.audit.append(rows.AUDIT_KINDS[at % 3], rows.AGENTS[at % len(rows.AGENTS)], f"item-{at}", {"n": at})
        leaves = {"ts": time.time() - DAY + 3600, "from": "Stage", "to": [], "text": "a day old", "class": "newsletter", "v": 2}
        kept = rows.radio_rows(150, self.now, 72)
        self.write_council({"news.jsonl": self.jsonl([leaves, *kept])})

        def arrive() -> None:
            news = {"ts": time.time(), "from": "Stage", "to": [], "text": NEWS, "class": "newsletter", "v": 2}
            self.write_council({"news.new": self.jsonl([{**leaves, "ts": time.time() - DAY - 1}, *kept, news])})
            (self.council / "news.new").replace(self.council / "news.jsonl")

        for name, events, wait in (("stream", 2, True), ("audit", 0, False)):
            probe = POLLED.replace("@NEWS@", json.dumps(NEWS)).replace("@EVENTS@", str(events)).replace("@WAIT@", json.dumps(wait)).replace("@ASK@", deck_kit.ASK_OPENED).replace("@ARRIVE@", ARRIVE)
            with deck_kit.on_opened_ask(self.httpd.hub, ARRIVE, arrive):
                found = self.driven(name, "polled", probe, {"tabTo": FIRST, "keys": ["ArrowDown", "ArrowDown"]})
            with self.subTest(page=name, part="a poll without news"):
                still = found["still"]
                self.assertTrue(still["polled"], found)
                self.assertFalse(still["told"], found)
                self.assertEqual((still["rebuilt"], still["same"], still["focused"]), (0, True, True), found)
                self.assertGreater(still["rows"], 10, found)
                if events:
                    self.assertGreaterEqual(still["unchanged"], 1, found)
            if wait:
                with self.subTest(page=name, part="a poll with news"):
                    told = found["news"]
                    self.assertTrue(told["arrived"], found)
                    self.assertEqual((told["focused"], told["onRow"], told["shown"], told["first"]), (told["key"], True, True, False), found)

    def test_chromium_with_5000_loaded_entries_the_document_holds_only_the_rows_shown(self):
        self.write_council({"news.jsonl": self.jsonl(rows.radio_rows(RADIO, self.now, 2))})
        spoken = [{"type": "user", "timestamp": iso(self.now - 30 - at * 2), "sessionId": "s1", "message": {"content": f"note {at}"}} for at in range(SPOKEN)][::-1]
        (self.projects / "many").mkdir(parents=True, exist_ok=True)
        (self.projects / "many" / "s1.jsonl").write_text(self.jsonl(spoken), encoding="utf-8")
        audit = self.httpd.hub.audit
        for at in range(MANY):
            audit.append(rows.AUDIT_KINDS[at % 3], rows.AGENTS[at % len(rows.AGENTS)], f"item-{at}", {"n": at})
        for name in rows.PAGES:
            found = self.driven(name, "many", HELD.replace("@MANY@", str(MANY)), {})
            for view in rows.VIEWS:
                with self.subTest(page=name, view=view):
                    seen = found[view]
                    self.assertTrue(0 <= seen["gap"] <= 16, seen)
                    self.assertEqual(seen["scrolls"], [], seen)
                    self.assertTrue(seen["inside"], seen)
                    self.assertLessEqual(seen["rows"], 120, seen)
                    self.assertLessEqual(seen["nodes"], 4000, seen)
                    if seen["loaded"] is not None:
                        self.assertGreaterEqual(seen["loaded"], MANY, seen)
            self.assertGreaterEqual(found["lines"]["loaded"], MANY, found["lines"])
            self.assertLessEqual(found["lines"]["rows"], 20, found["lines"])

    def test_chromium_reduced_motion_moves_nothing(self):
        rows.seed_rows(self, 150, 150)
        for name in rows.PAGES:
            found = self.driven(name, "calm", MOVED, {"media": CALM})
            self.assertTrue(found.pop("reduced"), found)
            for act, seen in found.items():
                with self.subTest(page=name, act=act):
                    self.assertEqual(seen["moving"], [], seen)
                    self.assertLessEqual(seen["places"], JUMP, seen)
                    if "view" in seen:
                        self.assertEqual(seen["view"], act, seen)

    def test_chromium_negative_control_with_motion_allowed_a_view_switch_fades(self):
        rows.seed_rows(self, 150, 150)
        found = self.driven("stream", "lively", MOVED, {})
        self.assertFalse(found.pop("reduced"), found)
        self.assertTrue(any(found[view]["moving"] for view in rows.VIEWS[1:]), found)


if __name__ == "__main__":
    unittest.main()
