"""Requirement 108 in Chromium: @ and # in the radio composer pick, send as ids and read back as mentions the pointer opens."""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_e2e_kit import HELPERS, OUT
from hub_e2e_radio import SPOT_OPEN
from kvb_orchestrator import skill_scripts

TYPE = """
  const type = async (field, words) => {
    field.focus();
    field.value = words;
    field.setSelectionRange(words.length, words.length);
    field.dispatchEvent(new Event("input", {bubbles: true}));
    await sleep(200);
  };
  const press = async (field, key) => {
    field.dispatchEvent(new KeyboardEvent("keydown", {key, bubbles: true, cancelable: true}));
    await sleep(120);
  };
  const listed = () => {
    const box = document.querySelector(".slash-list");
    return box ? {label: box.getAttribute("aria-label"), options: all(".slash-option", box).map((node) => [text(node.querySelector("strong")), node.getAttribute("aria-selected")])} : null;
  };
"""
COMPOSE = """(async () => {@HELPERS@@SPOT_OPEN@@TYPE@
  const form = spot ? await until(() => spot.querySelector("form.composer"), 15000) : null;
  if (!form) {
    return {error: "no composer"};
  }
  const [channel, recipient] = all("select", form);
  await until(() => [...recipient.options].some((option) => option.value === "Stage"), 8000);
  channel.value = "call";
  channel.dispatchEvent(new Event("change", {bubbles: true}));
  recipient.value = "Stage";
  const field = form.querySelector("textarea");
  await type(field, "ask @Ma");
  const ma = await until(listed, 4000);
  await press(field, "ArrowDown");
  const down = listed();
  await press(field, "ArrowUp");
  const up = listed();
  await press(field, "Escape");
  const closed = {list: listed(), value: field.value};
  await type(field, "ask @Ma");
  await until(listed, 4000);
  await press(field, "Enter");
  const agent = {value: field.value, list: listed()};
  await type(field, `${field.value}about #feat`);
  const feat = await until(listed, 4000);
  await press(field, "Tab");
  const task = {value: field.value, list: listed()};
  const before = new Set(all("#toasts .toast").map(text));
  form.querySelector('button[type="submit"]').click();
  const sent = await until(() => all("#toasts .toast").map(text).find((toast) => !before.has(toast) && toast.startsWith("Call to")), 20000);
  return {ma, down, up, closed, agent, feat, task, sent, left: field.value};
})()"""
HOVER = """(async () => {@HELPERS@
  await streamShowsAll();
  const entry = await until(() => all("#main .entry.k-radio").find((row) => row.querySelector('.mention[data-mention="agent"]')), 20000);
  if (!entry) {
    return {error: "no radio entry with a mention"};
  }
  const popup = document.getElementById("popup");
  const hover = async (node) => {
    node.dispatchEvent(new PointerEvent("pointerenter", {pointerType: "mouse"}));
    return until(() => popup.open && popup.getAttribute("aria-label"), 3000);
  };
  const agent = entry.querySelector('.mention[data-mention="agent"]');
  const task = entry.querySelector('.mention[data-mention="task"]');
  const shown = {text: text(entry.querySelector("p.text")), agent: [text(agent), agent.dataset.id], task: task ? [text(task), task.dataset.id] : null};
  const agentMenu = await hover(agent);
  const settings = Boolean(popup.querySelector(".agent-settings"));
  const focusKept = !popup.contains(document.activeElement);
  popup.querySelector('button[aria-label="Close"]').click();
  await sleep(200);
  const taskCard = task ? await hover(task) : null;
  return {shown, agentMenu, settings, focusKept, taskCard};
})()"""


def probe(template: str) -> str:
    return template.replace("@HELPERS@", HELPERS).replace("@SPOT_OPEN@", SPOT_OPEN).replace("@TYPE@", TYPE)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestAgentTaskMentions(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        self.claim("s3", "Main 2.0 session")
        self.relay_news()

    def relay_news(self) -> None:
        handled = []

        def relay() -> None:
            for script, args in self.scripts.calls[len(handled) :]:
                handled.append(script)
                if script == skill_scripts.RADIO and args[:2] == ["send", "call"]:
                    row = {"ts": time.time(), "from": "Operator", "to": [args[args.index("--to") + 1]], "text": args[-1], "class": "call", "v": 2}
                    with (self.council / "news.jsonl").open("a", encoding="utf-8") as handle:
                        handle.write(self.jsonl([row]))

        self.beside(relay)

    def test_chromium_picks_an_agent_and_a_task_sends_their_ids_and_hovers_them_in_the_stream(self):
        local = f"http://localhost:{self.port}/"
        steps = [
            {"width": 1366, "height": 768, "url": f"{local}#stream/radio", "wait": 1500, "probe": probe(COMPOSE), "shot": self.shot("1366-mentions-composer")},
            {"width": 1366, "height": 768, "url": f"{local}#stream", "wait": 1500, "probe": probe(HOVER), "shot": self.shot("1366-mentions-hover")},
        ]
        data = self.drive(steps, self.authenticator())
        (OUT / "chromium-mentions.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        composed, hovered = data["results"]
        self.assertNotIn("error", composed, composed)
        self.assertEqual(composed["ma"]["label"], "Agents", composed)
        self.assertEqual(composed["ma"]["options"][0], ["@Main 2.0", "true"], composed)
        if len(composed["ma"]["options"]) > 1:
            self.assertEqual(composed["down"]["options"][1][1], "true", composed)
            self.assertEqual(composed["up"]["options"][0][1], "true", composed)
        self.assertEqual(composed["closed"], {"list": None, "value": "ask @Ma"}, composed)
        self.assertEqual(composed["agent"], {"value": "ask @Main 2.0 ", "list": None}, composed)
        self.assertEqual((composed["feat"]["label"], composed["feat"]["options"][0][0]), ("Tasks", "#work/feature"), composed)
        self.assertEqual(composed["task"], {"value": "ask @Main 2.0 about #work/feature ", "list": None}, composed)
        self.assertTrue(composed["sent"], composed)
        self.assertEqual(composed["left"], "", composed)
        relayed = [args[-1] for script, args in self.scripts.calls if script == skill_scripts.RADIO and args[:2] == ["send", "call"]]
        self.assertEqual(len(relayed), 1, relayed)
        self.assertTrue(relayed[0].endswith("] ask @s3 about #work/feature"), relayed)
        stored = [row["text"].strip() for row in self.snapshot()["messages"]]
        self.assertIn("ask @s3 about #work/feature", stored)
        self.assertNotIn("error", hovered, hovered)
        self.assertEqual(hovered["shown"]["agent"], ["@Main 2.0", "s3"], hovered)
        self.assertEqual(hovered["shown"]["task"], ["#work/feature", "work/feature"], hovered)
        self.assertEqual((hovered["agentMenu"], hovered["settings"], hovered["focusKept"]), ("Main 2.0", True, True), hovered)
        self.assertEqual(hovered["taskCard"], "work/feature", hovered)


if __name__ == "__main__":
    unittest.main()
