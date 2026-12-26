from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

import hub_e2e_kit as base
import queue_kit
from test_hub_queue_controls import LEARNED
from test_hub_queue_overlay import fake_queue

GATE = {"position": 1, "id": "gate-3", "kind": "gate", "task": "work/feature", "session": "s1", "agent": "Skills", "class": "feature", "prio": 1, "waited_s": 120, "eta_s": None,
        "reason": "", "trace": [], "status": "waiting", "override": False}
OUT =Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-255-not-used-shots")))
WIDTHS = ((1366, 768), (390, 844))
PROBE = """(async () => {@HELPERS@
  const shell = () => document.querySelector("#dock-filter details#task-filter");
  const has = (words) => document.getElementById("main").textContent.includes(words);
  const front = () => document.querySelector("#main .match-deck > .match-card.front");
  const dealt = () => [...all("#main .match-deck > .match-card.front"), ...all('#main .match-deck-dot:not([data-turn="0"])')].map((node) => node.dataset.card).sort();
  const job = () => document.querySelector('#main .queue-tab .queue-cards > .queue-card[data-job="gate-3"]');
  const idle = () => document.querySelector("#main .queue-tab .queue-none");
  const nodes = () => all("#main svg .node[data-pick]").map((node) => node.dataset.pick).sort();
  const setQuery = (words) => ViewStore.set("filter.query", words);
  const visit = async (hash, ready) => {
    location.hash = hash;
    await screenShown(8000);
    return Boolean(await until(ready, 10000));
  };
  const menu = async (expect, keep) => {
    const panel = await until(shell, 8000);
    if (!panel) {
      return null;
    }
    if (!panel.open) {
      panel.querySelector(":scope > summary").click();
    }
    await until(() => panel.querySelector(".funnel-cat"), 4000);
    const find = () => panel.querySelector('.funnel-cat[data-cat="here:not-used"]');
    const tab = expect ? await until(find, 4000) : find();
    if (tab) {
      tab.click();
    }
    const pane = tab ? await until(() => panel.querySelector('.funnel-pane[data-cat="here:not-used"]:not([data-idle])'), 4000) : null;
    const list = pane ? pane.querySelector(".funnel-unused") : null;
    const box = pane ? pane.getBoundingClientRect() : null;
    const chips = list ? all(".funnel-unused-chip", list).map((chip) => {
      const rect = chip.getBoundingClientRect();
      return {word: text(chip), tip: chip.getAttribute("data-tip"), greyed: Number(getComputedStyle(chip).opacity) < 1,
        oneLine: rect.height < parseFloat(getComputedStyle(chip).fontSize) * 2.5, inside: rect.left >= box.left - 1 && rect.right <= box.right + 1};
    }) : [];
    const drawn = pane ? find() : null;
    const look = drawn ? drawn.getBoundingClientRect() : null;
    const found = {note: list ? list.getAttribute("aria-label") : "", chips, wide: document.documentElement.scrollWidth > innerWidth + 1, tab: drawn ? {
      off: drawn.hasAttribute("data-off"), count: text(drawn.querySelector(".funnel-item-count")), name: drawn.getAttribute("aria-label") || "", tip: drawn.getAttribute("data-tip") || "",
      title: drawn.hasAttribute("title"), word: Boolean(drawn.querySelector(".funnel-word")), glyph: Boolean(drawn.querySelector("svg, i")), greyed: Number(getComputedStyle(drawn).opacity) < 1,
      oneLine: look.height < parseFloat(getComputedStyle(drawn).fontSize) * 2.5} : null};
    if (!keep) {
      panel.open = false;
    }
    return found;
  };
  await screenShown(8000);
  await setQuery("kind:queue");
  await until(() => decodeURIComponent(location.hash).includes("kind:queue"), 6000);
  const list = await menu(false, false);

  await setQuery("");
  const queue = {all: await visit("#tasks/queue", job)};
  await setQuery("agent:zz-nobody");
  queue.cut = Boolean(await until(() => idle() && !job(), 10000));
  await setQuery("agent:Skills kind:queue");
  queue.kept = Boolean(await until(job, 10000));
  queue.menu = await menu(true, false);
  await setQuery("agent:Skills agent:zz-nobody");
  queue.both = Boolean(await until(() => idle() && !job(), 10000));

  const seen = async (words) => (await pagedAll(() => (has(words) ? [words] : []))).length > 0;
  const settle = async (check, ms) => {
    const end = Date.now() + ms;
    while (Date.now() < end) {
      if (await check()) {
        return true;
      }
      await sleep(300);
    }
    return false;
  };
  await setQuery("");
  const stream = {ready: await visit("#stream", () => document.querySelector('#main [data-panel="stream"] li.entry'))};
  await streamShowsAll();
  stream.all = await settle(async () => (await seen("gate red")) && (await seen("rebase please")), 10000);
  await setQuery("agent:Stage kind:queue");
  stream.cut = await settle(async () => (await seen("gate red")) && !(await seen("rebase please")), 10000);
  stream.menu = await menu(true, false);

  await setQuery("");
  const agents = {ready: await visit("#agents/orbit", () => nodes().length > 1)};
  agents.before = nodes();
  await setQuery("agent:zz-nobody");
  await until(() => nodes().length === 1, 10000);
  agents.alone = nodes();
  agents.one = agents.before.find((id) => !agents.alone.includes(id)) || "";
  await setQuery(`agent:"${agents.one}"`);
  await until(() => nodes().length === 2, 10000);
  agents.kept = nodes();

  await setQuery("");
  if (!(await visit("#tasks/match", front))) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const before = dealt();
  await setQuery("agent:zz-nobody kind:queue");
  const waits = (id) => /^(ask|bind|decision):/.test(id);
  await until(() => dealt().every(waits), 8000);
  const cut = {left: dealt(), waits: before.filter(waits), menu: await menu(true, false)};
  await setQuery("agent:zz-nobody OR kind:queue");
  const either = await menu(true, false);
  await setQuery("kind:queue");
  await until(() => dealt().length === before.length, 8000);
  const kept = dealt();
  const match = await menu(true, true);
  return {list, queue, stream, agents, before, cut, either, kept, match};
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestNotUsedHere(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        script = fake_queue(self.state.parent / "fake-skills", queue_kit.FAKE_QUEUE, [GATE])
        (script.parent / "learned.json").write_text(json.dumps(LEARNED), encoding="utf-8")
        (script.parent / "priority.json").write_text("[]", encoding="utf-8")
        self.httpd.hub.queue_order.script = script

    def test_chromium_cuts_by_agent_and_greys_what_a_page_does_not_use_at_1366_and_390(self):
        OUT.mkdir(parents=True, exist_ok=True)
        probe = PROBE.replace("@HELPERS@", base.HELPERS)
        steps = [{"width": width, "height": height, "url": f"{self.base}?{width}#tasks/list", "wait": 1500, "probe": probe, "shot": str(OUT / f"chromium-{width}-not-used-here.png")} for width, height in WIDTHS]
        data = self.drive(steps, None)
        (OUT / "chromium-not-used-here.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        for (width, _), found in zip(WIDTHS, data["results"], strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertIsNotNone(found["list"], found)
                self.assertIsNone(found["list"]["tab"], found)
                self.assertEqual({key: found["queue"][key] for key in ("all", "cut", "kept", "both")}, {"all": True, "cut": True, "kept": True, "both": True}, found)
                self.assertEqual([chip["word"] for chip in found["queue"]["menu"]["chips"]], [], found)
                self.assertEqual({key: found["stream"][key] for key in ("ready", "all", "cut")}, {"ready": True, "all": True, "cut": True}, found)
                self.assertEqual([chip["word"] for chip in found["stream"]["menu"]["chips"]], ["kind:queue"], found)
                agents = found["agents"]
                self.assertTrue(agents["ready"], found)
                self.assertEqual(len(agents["alone"]), 1, found)
                self.assertTrue(agents["one"], found)
                self.assertEqual(agents["kept"], sorted([*agents["alone"], agents["one"]]), found)
                self.assertTrue(found["before"], found)
                self.assertEqual(found["kept"], found["before"], found)
                self.assertTrue(found["cut"]["waits"], found)
                self.assertLess(len(found["cut"]["waits"]), len(found["before"]), found)
                self.assertEqual(found["cut"]["left"], found["cut"]["waits"], found)
                self.assertEqual([chip["word"] for chip in found["cut"]["menu"]["chips"]], ["kind:queue"], found)
                self.assertEqual([chip["word"] for chip in found["either"]["chips"]], ["OR", "kind:queue"], found)
                note = found["match"]["note"]
                self.assertTrue(note, found)
                tab = found["match"]["tab"]
                self.assertIsNotNone(tab, found)
                self.assertEqual((tab["off"], tab["count"], tab["greyed"], tab["title"], tab["word"], tab["glyph"], tab["oneLine"]), (True, "1", True, False, False, True, True), found)
                self.assertEqual(tab["name"], tab["tip"], found)
                self.assertIn(note.lower(), tab["name"].lower(), found)
                self.assertIn("kind:queue", tab["name"], found)
                chips = found["match"]["chips"]
                self.assertEqual([(chip["word"], chip["greyed"], chip["oneLine"], chip["inside"]) for chip in chips], [("kind:queue", True, True, True)], found)
                self.assertIn(note, chips[0]["tip"], found)
                self.assertFalse(found["list"]["wide"] or found["match"]["wide"], found)


if __name__ == "__main__":
    unittest.main()
