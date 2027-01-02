"""Exercise requirements 308, 313, 334 decision 3 and 410 decision 7: the machine panel of Controls › Queue at 900 px
keeps every name on one line and nothing overflows, each band is one track of two named thumbs, the thermal steps one
input per step, side and metric and one for polls, and Save shows only after a change, while Controls › Machine holds the
energy preference alone; a real thumb drag stages the band, one passkey saves it with a changed upper and lower, and a
reload shows them; Resources › Machine shows the gauges with the core median and max beside the package, links to
Controls › Queue and holds no control, which the 306 design check confirms at 900 and 1440 px."""

from __future__ import annotations

import copy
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
import queue_kit
import test_design_standard_e2e as design
import test_workbench_w4_e2e as w4
from hub_case import HubCase
from test_hub_queue_controls import LEARNED

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-313-shots")))
CONTROLS = "#tasks/queue"
ENERGY_LEAF = "#rules/machine"
GAUGES = "#resources/machine"
INIT = w4.GUARD.removesuffix("}") + """  window.localStorage.setItem("kvb-orchestrator.queue-tab", JSON.stringify("settings"));
}"""
UPPER = 78
STEPS = {"hold": {"upper": {"package": 85, "median": 90, "max": 99}, "lower": {"package": 80, "median": 85, "max": 94}},
         "light": {"upper": {"median": 82, "second": 96}, "lower": {"median": 77, "second": 91}}}
READING = {"package": 94.0, "min": 50.0, "median": 57.0, "second": 66.0, "max": 88.0}
RAISED = {"hold.upper.median": 92, "hold.lower.median": 88}
PATHS = [f"{step}.{side}.{metric}" for step in ("hold", "light") for side in ("upper", "lower") for metric in ("package", "min", "median", "second", "max")]
PANEL = """(async () => {@HELPERS@
  if (!(await until(() => document.querySelector('#main [data-control="thermal"] input'), 15000))) {
    return {error: text(document.getElementById("main"))};
  }
  const lines = (node) => {
    const style = getComputedStyle(node);
    const line = parseFloat(style.lineHeight) || parseFloat(style.fontSize) * 1.4;
    return Math.round(node.getBoundingClientRect().height / line);
  };
  const panel = document.querySelector("#main .mach-panel");
  const box = panel.getBoundingClientRect();
  const names = all("#main .mach-name").map((node) => ({name: text(node), lines: lines(node), wrap: getComputedStyle(node).whiteSpace}));
  const outside = all("#main .mach-panel *").filter((node) => node.getBoundingClientRect().right > box.right + 1).map((node) => String(node.className));
  const tips = all("#main .mach-control").map((node) => Boolean(node.getAttribute("data-tip") && node.getAttribute("aria-label")));
  const bands = all("#main .mach-band").map((track) => [track.dataset.band, all(".mach-thumb", track).map((thumb) => [thumb.getAttribute("role"), thumb.getAttribute("aria-label")])]);
  const save = document.querySelector("#main .mach-save");
  const before = save.hidden;
  const field = document.querySelector('#main [data-control="thermal"] input[data-path="hold.upper.median"]');
  const start = field.value;
  field.value = String(Number(start) - 1);
  field.dispatchEvent(new Event("input", {bubbles: true}));
  await rest();
  const after = save.hidden;
  field.value = start;
  field.dispatchEvent(new Event("input", {bubbles: true}));
  await rest();
  return {names, outside, tips, bands, before, after, back: save.hidden, gauges: all("#main .mach-gauge").length,
    fields: all('#main [data-control="thermal"] input').map((node) => [node.dataset.path, node.getAttribute("aria-label")]),
    controls: all("#main .mach-controls > [data-control]").map((node) => node.dataset.control), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
ENERGY = """(async () => {@HELPERS@
  const epp = await until(() => document.querySelector('#main [data-control="epp"] select'), 15000);
  if (!epp) {
    return {error: text(document.getElementById("main"))};
  }
  return {controls: all("#main .mach-controls > [data-control]").map((node) => node.dataset.control),
    steering: all('#main [role="slider"], #main input[type="range"], #main input[type="checkbox"], #main input[type="number"]').length, disabled: epp.disabled, tip: epp.getAttribute("data-tip")};
})()"""
SHOWS = """(async () => {@HELPERS@@DESIGN@
  const reading = () => document.querySelector('#main .mach-gauge[data-gauge="temp"] .mach-value');
  if (!(await until(() => reading() && text(reading()) !== "–", 15000))) {
    return {error: text(document.getElementById("main"))};
  }
  await rest();
  const temp = document.querySelector('#main .mach-gauge[data-gauge="temp"]');
  const steering = all('#main input:not([type="hidden"]), #main select, #main textarea, #main [role="slider"], #main .mach-save, #page-tools .mach-save').map((node) => node.tagName.toLowerCase());
  const link = document.querySelector("#page-tools .mach-steer, #main .mach-steer");
  const found = {hot: temp.classList.contains("is-hot"), capShown: !temp.querySelector(".mach-cap").hidden, cores: text(temp.querySelector(".mach-cores")), shown: text(reading()),
    gauges: all("#main .mach-gauge").map((node) => node.dataset.gauge), steering, link: link ? [link.getAttribute("href"), link.getAttribute("aria-label")] : null,
    steers: designFindings().filter((finding) => finding.rule === "steers"), wide: document.documentElement.scrollWidth > innerWidth + 1};
  if (!link) {
    return found;
  }
  link.click();
  found.followed = Boolean(await until(() => location.hash === "@CONTROLS@" && document.querySelector('#main [data-control="thermal"] input'), 8000));
  location.hash = "@GAUGES@";
  await until(() => reading() && text(reading()) !== "–", 8000);
  return found;
})()"""
LIMITS = {
    "cpu": {"lower": 70, "upper": 80, "stop": 95, "mayday": 99}, "ram": {"lower": 75, "upper": 82, "stop": 94, "mayday": 97},
    "swap": {"lower": 20, "upper": 60, "stop": 90, "mayday": 97}, "disk": {"lower": 70, "upper": 85, "stop": 95, "mayday": 98},
    "psi": {"lower": 1, "upper": 10, "stop": 30, "mayday": 60},
}
KIT = """
  const bandText = () => text(document.querySelector('#main [data-control="cpu"] .mach-value'));
  const thumb = (edge) => document.querySelector(`#main [data-control="cpu"] .mach-thumb.${edge}`);
  const field = (path) => document.querySelector(`#main [data-control="thermal"] input[data-path="${path}"]`);
  const ready = () => until(() => field("hold.upper.median") && field("hold.upper.median").value !== "" && bandText() !== "–" && thumb("upper").getAttribute("aria-disabled") === "false", 15000);
  const typed = async (path, value) => {
    field(path).value = String(value);
    field(path).dispatchEvent(new Event("input", {bubbles: true}));
    await rest();
  };
  const values = () => Object.fromEntries(Object.keys(@RAISED@).map((path) => [path, field(path) ? field(path).value : null]));
"""
READY = [
    "the page at rest with the CPU band and the thermal steps filled",
    """window.e2eWaits.rest().then(() => document.querySelector('#main [data-control="thermal"] input[data-path="hold.upper.median"]').value !== ""
      && document.querySelector('#main [data-control="cpu"] .mach-thumb.upper').getAttribute("aria-disabled") === "false")""",
]
COORDS = """(async () => {@HELPERS@@KIT@
  if (!(await ready())) {
    return {error: text(document.getElementById("main"))};
  }
  await rest();
  const track = document.querySelector('#main [data-control="cpu"] .mach-band').getBoundingClientRect();
  const grip = thumb("upper").getBoundingClientRect();
  return {from: [Math.round(grip.left + grip.width / 2), Math.round(grip.top + grip.height / 2)], to: [Math.round(track.left + track.width * @UPPER@ / 100), Math.round(grip.top + grip.height / 2)], band: bandText()};
})()"""
SAVE = """(async () => {@HELPERS@@KIT@
  const posts = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (String(path).startsWith("/api/machine") && init && init.method === "POST") {
      posts.push([String(path), JSON.parse(init.body).proof === undefined ? "sign" : JSON.parse(init.body).proof === null ? "unsigned" : "signed"]);
    }
    return send(path, init);
  };
  const asked = [];
  const credentials = navigator.credentials.get.bind(navigator.credentials);
  navigator.credentials.get = (options) => {
    asked.push(1);
    return credentials(options);
  };
  if (!(await ready())) {
    return {error: text(document.getElementById("main"))};
  }
  const save = document.querySelector("#main .mach-save");
  const dragged = {band: bandText(), staged: !save.hidden, upper: thumb("upper").getAttribute("aria-valuenow"), lower: thumb("lower").getAttribute("aria-valuenow"), focused: document.activeElement === thumb("upper")};
  for (const [path, value] of Object.entries(@RAISED@)) {
    await typed(path, value);
  }
  const staged = values();
  save.click();
  const after = await until(() => posts.length === 2 && document.querySelector("#main .mach-save").hidden, 15000);
  await rest();
  return {dragged, staged, asked: asked.length, after: Boolean(after), posts};
})()"""
HOLD = """(async () => {@HELPERS@@KIT@
  let polls = 0;
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    const answer = send(path, init);
    if (String(path).startsWith("/api/machine") && !(init && init.method === "POST")) {
      answer.then(() => { polls += 1; });
    }
    return answer;
  };
  if (!(await ready())) {
    return {error: text(document.getElementById("main"))};
  }
  await typed("hold.upper.median", 88);
  thumb("upper").focus();
  thumb("upper").dispatchEvent(new KeyboardEvent("keydown", {key: "ArrowDown", bubbles: true, cancelable: true}));
  await rest();
  const staged = polls;
  const polled = await until(() => polls > staged, 20000);
  await rest();
  return {polled: Boolean(polled), band: bandText(), field: field("hold.upper.median").value, save: document.querySelector("#main .mach-save").hidden};
})()"""
RELOAD = """(async () => {@HELPERS@@KIT@
  if (!(await until(() => Object.entries(@RAISED@).every(([path, value]) => field(path) && field(path).value === String(value)), 15000))) {
    return {error: text(document.getElementById("main"))};
  }
  return {values: values(), band: bandText(), upper: thumb("upper").getAttribute("aria-valuenow"), save: document.querySelector("#main .mach-save").hidden};
})()"""


def probe(source: str) -> str:
    names = {"@HELPERS@": base.HELPERS, "@KIT@": KIT, "@DESIGN@": design.DESIGN, "@CONTROLS@": CONTROLS, "@GAUGES@": GAUGES, "@UPPER@": str(UPPER), "@RAISED@": json.dumps(RAISED)}
    for key, value in names.items():
        source = source.replace(key, value)
    return source


def laid(steps: dict, values: dict[str, int]) -> dict:
    """Returns:
        A copy of steps with each `<step>.<side>.<metric>` of values set.
    """
    moved = copy.deepcopy(steps)
    for path, value in values.items():
        step, side, metric = path.split(".")
        moved[step][side][metric] = value
    return moved


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class PanelCase(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator
    sample = w4.TestWorkbenchResources.sample

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = int(time.time())
        self.start = now - now % 60 - w4.ROWS * 60
        folder = self.kept / "resources"
        folder.mkdir()
        rows = [{**self.sample(index), "t": now - 60 * (w4.ROWS - index), "temp_c": READING["package"], "throttle_pct": 58.0, "epp": "balance_performance",
                 "epp_choices": ["default", "performance", "balance_performance", "balance_power", "power"]} for index in range(w4.ROWS)]
        (folder / "samples.jsonl").write_text(self.jsonl(rows), encoding="utf-8")
        (folder / "tokens.jsonl").write_text("", encoding="utf-8")
        self.page_url = f"http://localhost:{self.port}/"

    def step(self, width: int, height: int, name: str, source: str, place: str) -> dict:
        """Args:
            width: the viewport width in px.
            height: the viewport height in px.
            name: the step's name in the URL and the screenshot.
            source: the probe.
            place: the hash the step opens, CONTROLS or GAUGES.

        Returns:
            The driver step.
        """
        return {"width": width, "height": height, "url": f"{self.page_url}?{width}-{name}{place}", "probe": probe(source), "shot": str(OUT / f"chromium-{width}-{name}.png")}

    def learned(self, script: Path, steps: dict) -> None:
        gate = {"reading": READING, "values": READING, "step": "none", "reason": "package 94 °C reaches the hold step 85 °C", "steps": steps, "polls": 3,
                "legacy": False, "bounds": {"temp_c": [40, 105], "polls": [1, 10]}, "note": None}
        (script.parent / "learned.json").write_text(json.dumps({**LEARNED, "load_limits": {**LEARNED["load_limits"], "held_nice": 1}, "thermal_gate": gate}), encoding="utf-8")
        self.httpd.hub.queue_order.stale()


class TestMachinePanel(PanelCase):
    def test_controls_queue_fits_900_px_with_one_line_names_two_named_thumbs_per_band_the_step_inputs_and_save_only_after_a_change(self):
        script = queue_kit.install(self, time.time())
        self.learned(script, STEPS)
        found = self.drive([self.step(900, 800, "machine", PANEL, CONTROLS)], None, init=INIT)["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["controls"], ["cpu", "ram", "thermal", "nice"])
        self.assertEqual(found["fields"], [[path, path.replace(".", " ")] for path in PATHS] + [["polls", "polls"]])
        self.assertTrue(found["names"])
        self.assertEqual([entry for entry in found["names"] if entry["lines"] != 1 or entry["wrap"] != "nowrap"], [])
        self.assertEqual(found["outside"], [])
        self.assertTrue(all(found["tips"]))
        self.assertEqual(found["bands"], [[metric, [["slider", f"{name} band {edge}"] for edge in ("lower", "upper")]] for metric, name in (("cpu", "CPU"), ("ram", "RAM"))])
        self.assertEqual((found["before"], found["after"], found["back"]), (True, False, True))
        self.assertEqual(found["gauges"], 0)
        self.assertFalse(found["wide"])

    def test_controls_machine_holds_energy_and_watch_limit_and_no_band_step_or_nachrangig(self):
        found = self.drive([self.step(900, 800, "energy", ENERGY, ENERGY_LEAF)], None, init=w4.GUARD)["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual((found["controls"], found["steering"]), (["epp", "inotify"], 0))
        self.assertTrue(found["disabled"])
        self.assertIn("not installed yet", found["tip"])

    def test_resources_machine_shows_the_gauges_with_the_core_median_and_max_links_to_controls_queue_and_holds_no_control_at_both_widths(self):
        script = queue_kit.install(self, time.time())
        self.learned(script, STEPS)
        steps = [self.step(width, height, f"shows-{width}", SHOWS, GAUGES) for width, height in design.WIDTHS]
        results = self.drive(steps, None, init=INIT)["results"]
        for (width, _), found in zip(design.WIDTHS, results, strict=True):
            with self.subTest(width=width):
                self.assertNotIn("error", found, found)
                self.assertEqual((found["hot"], found["capShown"]), (True, True))
                self.assertEqual((found["shown"], found["cores"]), (f"{READING['package']:.0f} °C", f"median {READING['median']:.0f} · second {READING['second']:.0f} · max {READING['max']:.0f} °C"))
                self.assertEqual(found["gauges"], ["temp", "throttle", "load", "clock", "throughput", "watches", "instances"])
                self.assertEqual(found["steering"], [])
                self.assertEqual(found["link"], [CONTROLS, "Controls › Queue"])
                self.assertEqual(found["steers"], [])
                self.assertTrue(found["followed"])
                self.assertFalse(found["wide"])

    def test_a_staged_band_and_step_value_survive_the_next_poll(self):
        script = queue_kit.install(self, time.time())
        self.learned(script, STEPS)
        self.write_council({"limits.json": LIMITS})
        found = self.drive([self.step(1366, 900, "hold", HOLD, CONTROLS)], None, init=INIT)["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found, {"polled": True, "band": "70–79 %", "field": "88", "save": False})

    def test_a_thumb_drag_and_a_changed_upper_and_lower_save_under_one_passkey_and_a_reload_shows_the_saved_values(self):
        script = queue_kit.install(self, time.time())
        self.learned(script, STEPS)
        self.write_council({"limits.json": LIMITS})
        coords = self.drive([self.step(1366, 900, "coords", COORDS, CONTROLS)], None, init=INIT)["results"][0]
        self.assertNotIn("error", coords, coords)
        self.assertEqual(coords["band"], "70–80 %")
        save = {**self.step(1366, 900, "save", SAVE, CONTROLS), "until": READY, "drag": [coords["from"], coords["to"]]}
        found = self.drive([save], self.authenticator(), init=INIT)["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["dragged"], {"band": f"70–{UPPER} %", "staged": True, "upper": str(UPPER), "lower": "70", "focused": True}, found)
        self.assertEqual(found["staged"], {path: str(value) for path, value in RAISED.items()})
        self.assertEqual((found["asked"], found["after"]), (1, True), found)
        self.assertEqual(found["posts"], [["/api/machine/sign", "sign"], ["/api/machine", "signed"]])
        jobs = queue_kit.queue_jobs(self)
        self.assertEqual([job["argv"] for job in jobs], [["config", "set", *(part for path, value in RAISED.items() for part in (f"load_limits.thermal.{path}", str(value)))]])
        self.assertTrue(all(job["proof"] is not None for job in jobs))
        self.assertEqual(json.loads((self.council / "limits.json").read_text(encoding="utf-8"))["cpu"], {**LIMITS["cpu"], "upper": UPPER})
        self.learned(script, laid(STEPS, RAISED))
        shown = self.drive([self.step(1366, 900, "reload", RELOAD, CONTROLS)], None, init=INIT)["results"][0]
        self.assertNotIn("error", shown, shown)
        self.assertEqual(shown, {"values": {path: str(value) for path, value in RAISED.items()}, "band": f"70–{UPPER} %", "upper": str(UPPER), "save": True})


if __name__ == "__main__":
    unittest.main()
