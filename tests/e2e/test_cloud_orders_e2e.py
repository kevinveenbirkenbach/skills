"""Orders to cloud agents in Chromium, from the button over the passkey to the list."""

from __future__ import annotations

import json
import sys
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_workbench_w4_e2e as w4
from cloud_order_case import TOPICS, OrderCase
from cloud_support import listed, stamp, write_list
from hub_e2e_browser import needs_chromium, shots
from hub_support import runner
from test_cloud_board_e2e import SHOWN
from test_design_standard_e2e import DESIGN

OUT = shots("cloud-order-shots")
SIZES = ((1440, 900), (1000, 800), (390, 844))
KIT = """
  const box = await until(() => board.querySelector(".cloud-order-box"), 5000);
  const seen = (node) => Boolean(node) && node.checkVisibility();
  const read = () => ({
    told: all(".cloud-stop-told p", box).map(text), buttons: all("button", box).filter(seen).map(text), prompts: window.cloudPrompts || [],
    states: Object.fromEntries(all(".cloud-lane", board).map((node) => [node.dataset.topic, node.dataset.state])), line: text(box.querySelector(".cloud-order-line")), at: name(document.activeElement), said: text(box.querySelector(".cloud-write-form > p")),
  });
  const refresh = () => {
    const clock = window.cloudClock || (window.cloudClock = Date.now.bind(Date));
    window.cloudAhead = (window.cloudAhead || 0) + 61000;
    Date.now = () => clock() + window.cloudAhead;
    window.dispatchEvent(new Event("focus"));
  };
  const settled = async (check) => {
    await needWithin(10000, "the board after the signed order", async () => {
      if (!check(read())) {
        refresh();
        await rest();
      }
      return check(read());
    });
    return read();
  };
"""
WATCH = """(async () => {@HELPERS@@SHOWN@@KIT@
  window.cloudPrompts = [];
  new MutationObserver(() => {
    const prompt = document.getElementById("passkey-prompt");
    if (prompt && window.cloudPrompts.at(-1) !== text(prompt)) {
      window.cloudPrompts.push(text(prompt));
    }
  }).observe(document.body, {childList: true, subtree: true});
  return read();
})()"""
STOPPED = """(async () => {@HELPERS@@SHOWN@@KIT@
  return settled((found) => found.states["walle-tv"] === "stopped" && !found.line && found.told.some((words) => words.startsWith("2 of 4")));
})()"""
GOING = """(async () => {@HELPERS@@SHOWN@@KIT@
  return settled((found) => !found.told.length && !found.line && found.states["walle-tv"] === "working");
})()"""
HANDOVER = """(async () => {@HELPERS@@SHOWN@@KIT@
  const asks = () => Object.fromEntries(all(".cloud-lane", board).map((lane) => [lane.dataset.topic, all(".cloud-details button", lane).filter(seen).map(text)]));
  all(".cloud-topic", board).map((node) => node.dataset.focus).forEach((id) => board.querySelector(`[data-focus="${id}"]`).click());
  const offered = asks();
  board.querySelector('[data-focus="handover:gui-look"]').click();
  const toast = await until(() => all("#toasts .toast").map(text).find((words) => words.includes("gui-look")), 20000);
  return {offered, toast, prompts: window.cloudPrompts};
})()"""
WRITE = """(async () => {@HELPERS@@SHOWN@@KIT@
  const form = box.querySelector(".cloud-write");
  const field = () => board.querySelector(".cloud-write textarea");
  if (@TYPE@) {
    form.querySelector("summary").click();
    form.querySelector("select").value = "o/r#9";
    form.querySelector("select").dispatchEvent(new Event("change"));
    field().value = "Take port 443.";
    field().dispatchEvent(new Event("input", {bubbles: true}));
    await need("the typed message in the storage of this browser", () => JSON.stringify(localStorage).includes("Take port 443."));
    return {kept: field().value};
  }
  const kept = [form.open, field().value];
  form.querySelector("select").value = "o/r#9";
  form.querySelector('button[type="submit"]').click();
  const toast = await until(() => all("#toasts .toast").map(text).find((words) => words.includes("gui-look")), 20000);
  const {said} = await settled((found) => found.said.endsWith(": read"));
  return {kept, toast, left: field().value, said};
})()"""
LOOK = """(async () => {@HELPERS@@DESIGN@@SHOWN@@KIT@
  await until(() => read().told.length === 3, 10000);
  box.querySelector(".cloud-write").open = true;
  await rest();
  const rect = (node) => node.getBoundingClientRect();
  const parts = all("button, summary, select, textarea, p", box).filter((node) => seen(node) && !(node.tagName === "P" && !text(node)));
  const cross = (one, two) => Math.min(rect(one).right, rect(two).right) - Math.max(rect(one).left, rect(two).left) > 1 && Math.min(rect(one).bottom, rect(two).bottom) - Math.max(rect(one).top, rect(two).top) > 1;
  const pen = document.createElement("canvas").getContext("2d", {willReadFrequently: true});
  const layers = (node) => (node ? [...layers(node.parentElement), getComputedStyle(node).backgroundColor] : []);
  const light = (colors) => { colors.forEach((color) => { pen.fillStyle = color; pen.fillRect(0, 0, 1, 1); }); return [...pen.getImageData(0, 0, 1, 1).data].slice(0, 3).map((one) => one / 255).map((one) => (one <= 0.04045 ? one / 12.92 : ((one + 0.055) / 1.055) ** 2.4)).reduce((sum, one, index) => sum + one * [0.2126, 0.7152, 0.0722][index], 0); };
  const contrast = (node) => { const [one, two] = [light([...layers(node), getComputedStyle(node).color]), light(layers(node))].sort((a, b) => b - a); return (one + 0.05) / (two + 0.05); };
  const tree = board.querySelector(".cloud-tree");
  tree.scrollTop = 0;
  return {
    told: read().told, links: all("a", box).map((node) => node.href), overlap: parts.flatMap((one, index) => parts.slice(index + 1).filter((two) => cross(one, two)).map((two) => [text(one), text(two)])), over: parts.filter((node) => rect(node).right > rect(board).right + 1).map(text),
    wide: document.documentElement.scrollWidth > innerWidth + 1 || tree.scrollWidth > tree.clientWidth + 1, dim: parts.filter((node) => contrast(node) < 4.5).map((node) => [text(node), contrast(node)]),
    nameless: all("button, a, select, textarea", box).filter((node) => !name(node)).length, findings: designFindings().map(({rule, key}) => `${rule}: ${key}`).filter((one) => one.includes("cloud-") || one.includes("overflow")), last: seen(all(".cloud-topic", board).at(-1)),
  };
})()"""


def probe(source: str) -> str:
    return source.replace("@HELPERS@", base.HELPERS).replace("@DESIGN@", DESIGN).replace("@SHOWN@", SHOWN).replace("@KIT@", KIT)


@needs_chromium
class TestCloudOrders(OrderCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.claim("s1", "Skills")
        self.pulls[12] = self.pulls[TOPICS["gui-look"]]
        self.listing()

    def listing(self) -> None:
        """Writes the list of the host's timer: all but core-perf obeyed the last stop or go."""
        lanes = [self.lane_row(topic, number) for topic, number in TOPICS.items()]
        done = {"number": 12, "url": "https://github.com/o/r/pull/12", "draft": False, "checks": "success"}
        write_list(self.kept, [*lanes, listed("docs-done", state="done", status={"state": "done"}, pull=done), listed("stage-bare")], 0, "")

    def lane_row(self, topic: str, number: int) -> dict:
        rows = [row for row in self.sender.sent if row[0] == f"o/r#{number}"]
        switches = [kind for _, kind, _, _ in rows if kind in ("stop", "go")]
        state = "stopped" if topic != "core-perf" and switches[-1:] == ["stop"] else "working"
        messages = [{"id": f"m-{index:012x}", "kind": kind, "from": name, "at": stamp(-1), "read": True, "answered": False} for index, (_, kind, name, _) in enumerate(rows)]
        pull = {"number": number, "url": f"https://github.com/o/r/pull/{number}", "draft": True, "checks": "success"}
        return listed(topic, state=state, status={"state": state}, pull=pull, messages=messages)

    def beside_the_page(self) -> None:
        """Runs the runner's lane and the timer of the list until the test ends."""
        ending = threading.Event()

        def loop() -> None:
            sent = -1
            while not ending.wait(0.2):
                self.lane.once()
                if len(self.sender.sent) != sent:
                    sent = len(self.sender.sent)
                    self.listing()

        thread = threading.Thread(target=loop, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 20)
        self.addCleanup(ending.set)

    def driven(self, steps: list[dict]) -> list[dict]:
        with unittest.mock.patch.object(self, "pin", return_value=self.signer):
            data = self.drive(steps, self.authenticator(), init=w4.GUARD)
        (OUT / f"{self.id().rsplit('.', 1)[-1]}.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        for found in data["results"]:
            self.assertNotIn("error", found, found)
        return data["results"]

    def step(self, source: str, **more: object) -> dict:
        return {"width": 1366, "height": 900, "shot": None, "probe": probe(source), **more}

    def opened(self, name: str) -> dict:
        return {"url": f"http://localhost:{self.port}/?{name}#agents/orbit"}

    def test_chromium_the_keyboard_stops_every_agent_lets_them_go_on_and_one_is_asked_to_hand_over(self):
        self.beside_the_page()
        before, stopped, going, handed = self.driven([
            self.step(WATCH, **self.opened("stop")),
            self.step(STOPPED, tabTo='[data-cloud-switch="stop"]', keys=["Enter"], shot=str(OUT / "chromium-1366-stopped.png")),
            self.step(GOING, tabTo='[data-cloud-switch="go"]', keys=["Enter"]),
            self.step(HANDOVER),
        ])
        words = runner.cloudorders.WORDS
        self.assertEqual((before["told"], before["buttons"]), ([], ["Stop all"]))
        (prompt,) = stopped["prompts"]
        for shown in (words["stop"], *(f"{topic} (o/r#{number})" for topic, number in TOPICS.items())):
            self.assertIn(shown, prompt)
        order = next(row for row in self.view()["orders"] if row["action"] == "stop")
        self.assertIn(order["id"], stopped["told"][0])
        self.assertTrue(stopped["told"][1].startswith("2 of 4 agents confirmed it: "), stopped["told"])
        self.assertTrue(stopped["told"][1].endswith("Not yet: core-perf, stage-bare"), stopped["told"])
        self.assertEqual({topic for topic, state in stopped["states"].items() if state == "stopped"}, {"walle-tv", "gui-look"})
        self.assertIn("closed in 1 of 1 repository", stopped["told"][2])
        self.assertIn(words["go"], going["prompts"][-1])
        self.assertEqual((going["told"], going["buttons"], going["at"]), ([], ["Stop all"], "Stop all"))
        self.assertEqual((stopped["line"], going["line"]), ("", ""))
        self.assertEqual(self.words(), ["stop", "go"])
        asks = ["Ask to hand over"]
        self.assertEqual(handed["offered"], {"walle-tv": asks, "core-perf": asks, "gui-look": asks, "docs-done": [], "stage-bare": []})
        self.assertIn("asked to hand over", handed["toast"])
        self.assertIn(words["handover"], handed["prompts"][-1])
        self.assertEqual([row[:3] for row in self.sender.sent if row[1] == "handover"], [("o/r#9", "handover", "Operator")])

    def test_chromium_the_keyboard_alone_stops_every_agent_and_lets_them_go_on_at_each_width(self):
        self.beside_the_page()
        steps = [step for width, height in SIZES for step in (
            self.step(WATCH, **self.opened(f"keys-{width}"), width=width, height=height),
            self.step(STOPPED, width=width, height=height, tabTo='[data-cloud-switch="stop"]', keys=["Enter"]),
            self.step(GOING, width=width, height=height, tabTo='[data-cloud-switch="go"]', keys=["Enter"]),
        )]
        found = self.driven(steps)
        for (width, _), stopped, going in zip(SIZES, found[1::3], found[2::3], strict=True):
            with self.subTest(width=width):
                self.assertEqual({topic for topic, state in stopped["states"].items() if state == "stopped"}, {"walle-tv", "gui-look"})
                self.assertEqual((going["told"], going["buttons"], going["at"]), ([], ["Stop all"], "Stop all"))
        self.assertEqual(self.words(), ["stop", "go"] * len(SIZES))

    def test_chromium_a_message_survives_a_reload_and_goes_to_the_one_agent_it_is_for(self):
        self.beside_the_page()
        typed, sent = self.driven([self.step(WRITE.replace("@TYPE@", "true"), **self.opened("keep-typed-first")), self.step(WRITE.replace("@TYPE@", "false"), **self.opened("keep-typed-again"))])
        self.assertEqual((typed["kept"], sent["kept"]), ("Take port 443.", [True, "Take port 443."]))
        self.assertIn("message sent", sent["toast"])
        self.assertEqual((sent["left"], sent["said"]), ("", "Your last message to gui-look: read"))
        self.assertEqual(self.sender.sent, [("o/r#9", "say", "Operator", "Take port 443.")])

    def test_chromium_the_box_of_a_stop_fits_at_each_width_light_and_dark(self):
        self.lane.start(0.05)
        self.ended(self.ordered("stop", "", *TOPICS))
        created = self.view()["standing"]["created"]
        self.settle(lambda: int(time.time()) > created)
        self.listing()
        hub = self.httpd.hub
        for theme in ("light", "dark"):
            hub.settings.put({**hub.settings.get(), "theme": theme}, hub.settings.get())
            steps = [self.step(LOOK, **self.opened(f"{theme}-{width}"), width=width, height=height, shot=str(OUT / f"chromium-{width}-{theme}.png")) for width, height in SIZES]
            for (width, _), found in zip(SIZES, self.driven(steps), strict=True):
                with self.subTest(theme=theme, width=width):
                    self.assertEqual(len(found["told"]), 3)
                    self.assertEqual(found["links"], ["https://claude.ai/code"])
                    self.assertEqual({key: found[key] for key in ("overlap", "over", "wide", "dim", "nameless", "findings", "last")}, {"overlap": [], "over": [], "wide": False, "dim": [], "nameless": 0, "findings": [], "last": True})


if __name__ == "__main__":
    unittest.main()
