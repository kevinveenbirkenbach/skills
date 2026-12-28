from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
import test_workbench_w4_e2e as w4
from kvb_orchestrator import skill_scripts

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "radio-history-shots")))
WIDTHS = [(width, height) for width, height in base.WIDTHS if width in (1366, 390)]
FLOW = """(async () => {@HELPERS@
  localStorage.removeItem("kvb-orchestrator.radio-sent");
  const posted = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (/^\\/api\\/(board\\/broadcast|messages)$/.test(String(path))) {
      posted.push(String(path));
    }
    return send(path, init);
  };
  const form = () => document.querySelector("#main .radio-page .radio-speak form.composer");
  if (!(await screenShown(8000)) || !(await until(form, 8000))) {
    return {error: text(document.getElementById("main"))};
  }
  await rest();
  const field = () => form().querySelector("textarea");
  const [channel, recipient] = all("select", form());
  const look = () => ({text: field().value, channel: channel.value, to: recipient.value});
  const list = () => document.querySelector('.slash-list[aria-label="Sent messages"]');
  const rows = () => (list() ? all(".slash-option", list()).map((node) => text(node.querySelector("strong"))) : null);
  const key = async (name, extra) => {
    const event = new KeyboardEvent("keydown", {key: name, bubbles: true, cancelable: true, ...extra});
    field().dispatchEvent(event);
    await rest();
    return event.defaultPrevented;
  };
  const type = async (words) => {
    field().focus();
    field().value = words;
    field().dispatchEvent(new Event("input", {bubbles: true}));
    await rest();
  };
  const toasts = () => all("#toasts .toast").map(text);
  const transmit = async (words, cls, to) => {
    await need("the PTT button after the last message", () => !form().querySelector('button[type="submit"].ptt').disabled);
    channel.value = cls;
    channel.dispatchEvent(new Event("change", {bubbles: true}));
    if (to) {
      await until(() => [...recipient.options].some((option) => option.value === to), 8000);
      recipient.value = to;
    }
    await type(words);
    const before = new Set(toasts());
    form().querySelector('button[type="submit"].ptt').click();
    return until(() => toasts().find((line) => !before.has(line) && line.includes(": sent")), 15000);
  };
  const first = await transmit("main is green @WIDTH@", "broadcast", "");
  const gate = await transmit("ask Stage about gate 15 @WIDTH@", "post", "Stage 2.0");
  await type("");
  channel.value = "call";
  const arrows = {up1: [await key("ArrowUp"), look()], up2: [await key("ArrowUp"), look()], down1: [await key("ArrowDown"), look()], down2: [await key("ArrowDown"), look()]};
  await type("typed words");
  field().setSelectionRange(3, 3);
  arrows.typed = [await key("ArrowUp"), look()];
  await type("");
  channel.value = "call";
  const search = {prevented: await key("r", {ctrlKey: true}), opened: rows()};
  await type("gate");
  search.filtered = rows();
  search.enter = [await key("Enter"), look(), Boolean(list())];
  await type("");
  form().querySelector(".composer-recall").click();
  await rest();
  const clock = {opened: rows(), box: list() ? [list().getBoundingClientRect().left >= 0, list().getBoundingClientRect().right <= innerWidth + 1] : null};
  clock.escape = [await key("Escape"), Boolean(list())];
  await type("");
  channel.value = "call";
  location.hash = "#stream";
  await streamShowsAll();
  const mine = await until(() => all("#main li.entry[data-sent]").find((node) => text(node).includes("ask Stage about gate 15 @WIDTH@")), 15000);
  let again = null;
  if (mine) {
    const box = mine.getBoundingClientRect();
    mine.dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true, clientX: box.left + 20, clientY: box.top + 10}));
    const item = await until(() => all(".ctx-menu .ctx-item").find((node) => text(node.querySelector(".ctx-label")) === "Use again"), 4000);
    if (item) {
      item.click();
      await need("the composer of the Radio tab", form);
      await rest();
    }
    again = {offered: Boolean(item), filled: form() ? look() : null};
  }
  await rest();
  return {first, gate, arrows, search, clock, again, posted, wide: document.documentElement.scrollWidth > innerWidth + 1, violations: window.e2eViolations || null};
})()"""


def probe(width: int) -> str:
    return FLOW.replace("@HELPERS@", base.HELPERS).replace("@WIDTH@", str(width))


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestRadioHistory(base.OrchestratorE2ECase):
    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.claim("s9", "Stage 2.0")
        self.local = f"http://localhost:{self.port}/"
        self.relay_news()

    def relay_news(self) -> None:
        handled = []

        def relay() -> None:
            for script, args in self.scripts.calls[len(handled) :]:
                handled.append(script)
                if script == skill_scripts.RADIO:
                    cls = args[1] if args[0] == "send" else args[0]
                    to = [args[args.index("--to") + 1]] if "--to" in args else []
                    row = {"ts": time.time(), "from": "Operator", "to": to, "text": args[-1], "class": cls, "v": 2}
                    with (self.council / "news.jsonl").open("a", encoding="utf-8") as handle:
                        handle.write(self.jsonl([row]))

        self.beside(relay)

    def steps(self) -> list[dict]:
        return [{"width": width, "height": height, "url": f"{self.local}?{width}-history#radio", "probe": probe(width), "shot": self.shot(f"{width}-radio-history")} for width, height in WIDTHS]

    def test_chromium_recalls_sent_messages_by_arrows_ctrl_r_the_clock_and_use_again_without_sending(self):
        data = self.drive(self.steps(), self.authenticator(), init=w4.GUARD)
        (OUT / "chromium-history.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        for result, (width, _) in zip(data["results"], WIDTHS, strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", result, result)
                gate = {"text": f"ask Stage about gate 15 {width}", "channel": "post", "to": "Stage 2.0"}
                self.assertTrue(result["first"] and result["gate"], result)
                arrows = result["arrows"]
                self.assertEqual(arrows["up1"], [True, gate], arrows)
                self.assertEqual((arrows["up2"][0], arrows["up2"][1]["text"], arrows["up2"][1]["channel"]), (True, f"main is green {width}", "broadcast"), arrows)
                self.assertEqual(arrows["down1"][1]["text"], gate["text"], arrows)
                self.assertEqual((arrows["down2"][0], arrows["down2"][1]["text"]), (True, ""), arrows)
                self.assertEqual((arrows["typed"][0], arrows["typed"][1]["text"]), (False, "typed words"), arrows)
                search = result["search"]
                self.assertEqual((search["prevented"], search["opened"]), (True, [gate["text"], f"main is green {width}"]), search)
                self.assertEqual(search["filtered"], [gate["text"]], search)
                self.assertEqual(search["enter"], [True, gate, False], search)
                self.assertEqual(result["clock"], {"opened": [gate["text"], f"main is green {width}"], "box": [True, True], "escape": [True, False]}, result)
                self.assertEqual(result["again"], {"offered": True, "filled": gate}, result)
                self.assertEqual(result["posted"], ["/api/board/broadcast", "/api/messages"], result)
                self.assertEqual((result["wide"], w4.quiet(result["violations"])), (False, []), result)
        sent = [args for script, args in self.scripts.calls if script == skill_scripts.RADIO]
        self.assertEqual(len(sent), 2 * len(WIDTHS), sent)


if __name__ == "__main__":
    unittest.main()
