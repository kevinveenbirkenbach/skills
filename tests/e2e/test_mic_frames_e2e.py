from __future__ import annotations

import json
import os
import re
import shutil
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import tempfile

import hub_e2e_kit as base
import hub_support
from hub_case import HubCase

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-031-shots")))
TEMPLATES = hub_support.HUB / "templates"
SCAN = """
  const shown = (node) => Boolean(node && node.getClientRects().length);
  const submits = (node, field) => Boolean(field.form) && [node, ...node.querySelectorAll("button")].some((one) => one instanceof HTMLButtonElement && one.type === "submit" && one.form === field.form);
  const scan = () => all("button.mic").filter(shown).map((button) => {
    const field = document.getElementById(button.getAttribute("aria-controls"));
    const frame = button.closest(".mic-frame");
    if (!field || !frame || field.parentElement !== frame) {
      return {id: button.getAttribute("aria-controls"), framed: false};
    }
    const line = frame.classList.contains("mic-line");
    const [outer, mic, text] = [frame.getBoundingClientRect(), button.getBoundingClientRect(), field.getBoundingClientRect()];
    const foot = line ? null : frame.querySelector(":scope > .mic-foot");
    const tail = line ? [...frame.children].slice([...frame.children].indexOf(button) + 1) : [];
    const end = line ? frame.lastElementChild.getBoundingClientRect() : null;
    const spans = (box) => Math.abs(box.top - outer.top - 1) <= 1 && Math.abs(outer.bottom - 1 - box.bottom) <= 1;
    return {
      id: field.id, label: field.getAttribute("aria-label") || "", framed: true, line,
      last: line ? [...frame.children].slice([...frame.children].indexOf(field) + 1, [...frame.children].indexOf(button)).every((node) => node.matches(".mic-expand, .answer-recall")) && [...frame.children].indexOf(field) < [...frame.children].indexOf(button) && tail.every((node) => submits(node, field)) : Boolean(foot) && button.parentElement === foot && [field.nextElementSibling, field.nextElementSibling && field.nextElementSibling.matches(".mic-chips") ? field.nextElementSibling.nextElementSibling : null].includes(foot) && [...foot.children].slice([...foot.children].indexOf(button) + 1).every((node) => submits(node, field) || node.matches(".mayday-toggle")),
      fits: line ? spans(mic) && Math.abs(outer.right - 1 - end.right) <= 1 : mic.bottom <= outer.bottom && mic.top >= text.bottom - 1,
      divider: line ? getComputedStyle(button).borderLeftWidth : getComputedStyle(foot).borderTopWidth,
      clear: line ? text.right <= mic.left + 0.5 : true,
      send: tail.map((node) => ({fits: spans(node.getBoundingClientRect()), divider: getComputedStyle(node).borderLeftWidth, own: getComputedStyle(node).borderTopWidth,
        painted: getComputedStyle(node).backgroundColor !== "rgba(0, 0, 0, 0)"})),
    };
  });
  const ring = (field) => {
    field.focus();
    const frame = field.closest(".mic-frame");
    return [getComputedStyle(frame).outlineStyle, getComputedStyle(field).outlineStyle];
  };
  const wide = () => document.documentElement.scrollWidth > innerWidth + 1;
"""
STREAM = """(async () => {@HELPERS@@SCAN@
  const field = await until(() => document.querySelector('#page-tools input[type="search"]'), 15000);
  await until(() => field.closest(".mic-frame"), 4000);
  await wholeEntry(await untilPaged(() => document.querySelector("#main li.entry.k-decision.waiting"), 8000));
  const other = await until(() => document.querySelector("#main .option.other .mic-frame"), 8000);
  const extra = document.body.appendChild(document.createElement("textarea"));
  await sleep(100);
  extra.remove();
  await sleep(100);
  const sends = other.closest("form").querySelectorAll("button[type=submit]").length;
  return {mics: scan(), sends, ring: ring(field), wide: wide()};
})()"""
RULES = """(async () => {@HELPERS@@SCAN@
  await controlsTab("rules");
  (await until(() => document.querySelector("#main [data-new-rule]"), 4000)).click();
  await until(() => document.querySelector("#sheet .rule-form .mic-frame"), 4000);
  return {mics: scan(), wide: wide()};
})()"""
RADIO = """(async () => {@HELPERS@@SCAN@
  const page = await radioPage();
  const area = page ? await until(() => page.querySelector("form.composer textarea"), 15000) : null;
  await until(() => area.closest(".mic-frame"), 4000);
  const foot = area.closest(".mic-frame").querySelector(".mic-foot");
  const first = [...foot.children].find((node) => !node.hidden);
  const mic = foot.querySelector(":scope > button.mic");
  const idle = getComputedStyle(mic).backgroundColor;
  mic.setAttribute("aria-pressed", "true");
  await sleep(300);
  const recording = getComputedStyle(mic).backgroundColor;
  mic.setAttribute("aria-pressed", "false");
  await sleep(300);
  area.style.height = "260px";
  await sleep(100);
  const after = scan().find((entry) => entry.id === area.id);
  return {mics: scan(), first: first.textContent.trim() || first.getAttribute("aria-label"), records: all("button", foot).filter((button) => button.textContent.trim() === "Record").length, looks: idle !== recording, resized: after, ring: ring(area), wide: wide()};
})()"""
MATCH = """(async () => {@HELPERS@@SCAN@
  await screenShown(8000);
  if (!(await until(() => all("#main button.mic").find(shown), 15000))) {
    return {error: "no mic on Match", main: text(document.getElementById("main")).slice(0, 300)};
  }
  await sleep(300);
  return {mics: scan(), here: all("#main button.mic").filter(shown).length, wide: wide()};
})()"""
AGENT = """(async () => {@HELPERS@@SCAN@
  await screenShown(8000);
  const link = await until(() => all("#main button.agent-link").find(shown), 15000);
  if (!link) {
    return {error: "no agent link", main: text(document.getElementById("main")).slice(0, 300)};
  }
  link.click();
  if (!(await until(() => document.getElementById("popup").open && document.querySelector("#popup form.popup-form .mic-frame"), 8000))) {
    return {error: "no agent page"};
  }
  await sleep(300);
  return {mics: scan(), here: all("#popup button.mic").filter(shown).length, wide: wide()};
})()"""
COMMAND = """(async () => {@HELPERS@@SCAN@
  await screenShown(8000);
  document.getElementById("palette-open").click();
  const field = await until(() => document.querySelector('.palette-box input[aria-label="Command"]'), 8000);
  if (!field || !(await until(() => field.closest(".mic-frame"), 4000))) {
    return {error: "no framed command line"};
  }
  await Promise.all(field.closest(".palette-box").getAnimations().map((one) => one.finished.catch(() => null)));
  const mics = scan();
  return {mics, command: mics.find((entry) => entry.id === field.id) || null, ring: ring(field), wide: wide()};
})()"""


def probe(template: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS).replace("@SCAN@", SCAN)


class TestMicSource(unittest.TestCase):
    def test_no_page_module_but_the_mic_helper_inserts_a_mic_button(self):
        callers = [name for name, path in hub_support.template_files(TEMPLATES, ".js") if name != "page-mic.js" and re.search(r"micButton\(", path.read_text(encoding="utf-8"))]
        self.assertEqual(callers, [])


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestMicFrames(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        self.claim("s1", "Skills")
        decided = self.tool("decision_request", {"question": "Merge the mic frames?", "options": hub_support.OPTIONS, "agent": "Skills", "recommended": ""})
        self.assertFalse(decided["isError"], decided)
        self.snapshot()
        self.page_url = f"http://localhost:{self.port}/"

    def check_mics(self, mics: list[dict]) -> None:
        self.assertTrue(mics)
        for entry in mics:
            with self.subTest(field=entry["id"]):
                self.assertTrue(entry["framed"], entry)
                self.assertEqual((entry["last"], entry["fits"], entry["divider"], entry["clear"]), (True, True, "1px", True), entry)

    def test_chromium_joins_every_mic_into_its_field_frame_at_three_widths(self):
        steps = []
        for width, height in base.WIDTHS:
            shot = OUT / f"chromium-{width}"
            steps += [
                {"width": width, "height": height, "url": f"{self.page_url}?{width}#stream", "wait": 1200, "probe": probe(STREAM), "shot": f"{shot}-stream.png"},
                {"width": width, "height": height, "url": f"{self.page_url}?{width}-rules#rules", "wait": 1200, "probe": probe(RULES), "shot": f"{shot}-rules.png"},
                {"width": width, "height": height, "url": f"{self.page_url}?{width}-radio#radio", "wait": 1200, "probe": probe(RADIO), "shot": f"{shot}-radio.png"},
                {"width": width, "height": height, "url": f"{self.page_url}?{width}-match#tasks/match", "wait": 1200, "probe": probe(MATCH), "shot": f"{shot}-match.png"},
                {"width": width, "height": height, "url": f"{self.page_url}?{width}-agent#stream", "wait": 1200, "probe": probe(AGENT), "shot": f"{shot}-agent.png"},
                {"width": width, "height": height, "url": f"{self.page_url}?{width}-command#stream", "wait": 1200, "probe": probe(COMMAND), "shot": f"{shot}-command.png"},
            ]
        data = self.drive(steps, None)
        (OUT / "chromium-mic-frames.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        results = iter(data["results"])
        for width, _ in base.WIDTHS:
            stream, rules, radio, match, agent, command = (next(results) for _ in range(6))
            with self.subTest(width=width):
                for found in (stream, rules, radio, match, agent, command):
                    self.assertNotIn("error", found, found)
                    self.check_mics(found["mics"])
                    self.assertFalse(found["wide"])
                self.assertGreater(match["here"], 0, match)
                self.assertGreater(agent["here"], 0, agent)
                self.assertTrue(command["command"] and command["command"]["line"], command)
                self.assertEqual(command["ring"], ["solid", "none"])
                other = [entry for entry in stream["mics"] if entry["label"].startswith("Other answer to ")]
                self.assertEqual([entry["send"] for entry in other], [[{"fits": True, "divider": "1px", "own": "0px", "painted": True}]], other)
                self.assertEqual(stream["sends"], 1)
                self.assertEqual(stream["ring"], ["solid", "none"])
                self.assertEqual(radio["ring"], ["solid", "none"])
                self.assertEqual((radio["first"], radio["records"]), ("Attach files", 0))
                self.assertTrue(radio["looks"])
                self.assertEqual((radio["resized"]["last"], radio["resized"]["fits"]), (True, True), radio["resized"])


if __name__ == "__main__":
    unittest.main()
