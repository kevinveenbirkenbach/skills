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

import tempfile

import hub_e2e_kit as base
import queue_kit
from hub_case import HubCase
from test_hub_queue_controls import LEARNED

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-265-270-shots")))
RIDE = {"id": "o3", "scope": "test/e2e", "repository": None, "job": None, "field": "slots", "value": 3, "by": "Operator"}
VALUES = {"cpu": {"learned": 30, "effective": 30, "override": None}, "ram": {"learned": 12.5, "effective": 12.5, "override": None},
          "disk": {"learned": 2, "effective": 2, "override": None}, "slots": {"learned": 2, "effective": 3, "override": RIDE},
          "cores_min": {"learned": 1, "effective": 1, "override": None}, "cores_max": {"learned": 8, "effective": 8, "override": None}}
READ = """
  const panel = () => document.querySelector("#main .queue-tab");
  const wide = () => document.documentElement.scrollWidth > innerWidth + 1;
  const sub = async (id, ready) => {
    (await until(() => document.getElementById(`queue-sub-${id}`), 8000)).click();
    const shown = await e2eWaits.until(() => panel() && ready(), 8000);
    await rest();
    return shown;
  };
  const open = async (id, ready) => {
    await screenShown(8000);
    await queuePage();
    return sub(id, ready);
  };
  const signs = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (String(path) === "/api/sign") {
      signs.push(JSON.parse(init.body).items.map((item) => item.argv));
    }
    return send(path, init);
  };
  const change = (node, value) => {
    node.value = value;
    node.dispatchEvent(new Event("change", {bubbles: true}));
  };
"""
TABLE = """(async () => {@HELPERS@@READ@
  const row = (await open("settings", () => panel().querySelector(".queue-group"))) && (await untilPaged(() => panel().querySelector('[data-control="test/e2e"]'), 8000));
  if (!row) {
    return {error: text(document.getElementById("main"))};
  }
  const cells = all("td", row).map((cell) => text(cell));
  const symbols = all("[data-symbol]", row).map((node) => node.dataset.symbol);
  row.querySelector("th button").click();
  const history = await until(() => panel().querySelector('[data-history="test/e2e"] li'), 4000);
  const overrides = all("[data-override]", panel()).map((node) => node.dataset.override);
  change(row.querySelector('[data-cell="ram"] input'), "20");
  const duration = await until(() => document.querySelector('[aria-label="How long the staged overrides hold"]'), 4000);
  change(duration, "4h");
  document.querySelector("[data-queue-apply]").click();
  await until(() => !document.querySelector("[data-queue-apply]"), 8000);
  return {cells, symbols, history: Boolean(history), overrides, signs, wide: wide()};
})()"""
CARD = """(async () => {@HELPERS@@READ@
  if (!(await open("now", () => panel().querySelector('[data-job="q-3"]')))) {
    return {error: text(document.getElementById("main"))};
  }
  const mini = panel().querySelector('[data-job="q-3"]');
  const fits = mini.scrollHeight <= mini.clientHeight + 1 && !mini.querySelector("[data-slider]") && !wide();
  mini.click();
  const card = () => document.querySelector('#sheet .queue-sheet[data-job="q-3"] .queue-sheet-tune');
  if (!(await until(() => card() && card().querySelector('[data-slider="ram"]'), 4000))) {
    return {error: "no sheet sliders"};
  }
  const sliders = all("[data-slider]", card()).map((node) => node.dataset.slider);
  const scope = card().querySelector('[data-slider="ram"] select').value;
  change(card().querySelector('[data-slider="ram"] select'), "job");
  change(card().querySelector('[data-slider="ram"] input'), "20");
  change(card().querySelector('[data-slider="cpu"] input'), "40");
  const cores = text(card().querySelector("[data-cores]"));
  const coreRange = [card().querySelector('[data-slider="cores_max"] input').min, card().querySelector('[data-slider="cores_max"] input').max];
  change(card().querySelector('[data-slider="cores_max"] input'), "16");
  const apply = await until(() => card().querySelector("[data-card-apply]"), 4000);
  const label = text(apply);
  change(card().querySelector(".queue-duration"), "1h");
  card().querySelector("[data-card-apply]").click();
  await until(() => signs.length, 8000);
  const opened = await until(() => document.querySelector("#sheet [data-open-kind]"), 4000);
  opened.click();
  const row = await until(() => document.querySelector('[data-control="test/e2e"]'), 4000);
  return {fits, sliders, scope, label, signs, cores, coreRange, opened: Boolean(row)};
})()"""
BATCH = """(async () => {@HELPERS@@READ@
  if (!(await open("now", () => panel().querySelector('[data-job="q-3"]')))) {
    return {error: text(document.getElementById("main"))};
  }
  const actionsOf = (root) => all(".queue-action", root).map((node) => [node.dataset.action, node.getAttribute("aria-label"), text(node)]);
  const onCard = actionsOf(panel().querySelector('[data-job="q-3"]'));
  let actions = [];
  for (const id of ["q-3", "q-2"]) {
    panel().querySelector(`[data-job="${id}"]`).click();
    const box = await until(() => document.querySelector(`#sheet .queue-sheet[data-job="${id}"] .queue-pick`), 4000);
    if (!box) {
      return {error: `no pick in the sheet of ${id}`};
    }
    actions = actions.length ? actions : [...onCard, ...actionsOf(document.querySelector("#sheet .queue-sheet"))];
    box.checked = true;
    box.dispatchEvent(new Event("change", {bubbles: true}));
  }
  document.querySelector('#sheet [aria-label="Close"]').click();
  const bar = await until(() => panel().querySelector(".queue-batch"), 4000);
  bar.querySelector('[data-action="override"]').click();
  await until(() => signs.length, 8000);
  await rest();
  return {actions, signs, wide: wide()};
})()"""
LEFT = """(async () => {@HELPERS@@READ@
  await open("now", () => panel().querySelector(".queue-cards"));
  return {waiting: all('.queue-card[data-status="waiting"]', panel()).map((node) => node.dataset.job)};
})()"""


def probe(source: str) -> str:
    return source.replace("@HELPERS@", base.HELPERS).replace("@READ@", READ)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestQueueLayersAndControls(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        self.script = queue_kit.install(self, now)
        learning = {"source": "branch", "subkind": "test/e2e", "values": VALUES, "cores": {"granted": None, "online": 20}}
        rows = [{**row, "learning": learning} if row["id"] == "q-3" else row for row in queue_kit.waiting_rows()]
        self.rows(rows)
        table = [{"kind": "test/e2e", "base": "test", "runs": 3, "source": "subkind", "slots": {"learned": 2, "override": {**RIDE, "expires": now + 7200, "at": now}, "effective": 3},
                  "ram": {"learned": 12.5, "override": None, "effective": 12.5}, "cpu": {"learned": 30, "override": None, "effective": 30},
                  "history": [{"id": f"r{n}", "end": now - 100 + n, "ram": 12.5, "cpu": 30, "weight": w} for n, w in enumerate((1, 1, 2))]}]
        learned = {**LEARNED, "table": table, "overrides": [{**RIDE, "expires": now + 7200, "at": now, "learned": 2}]}
        (self.script.parent / "learned.json").write_text(json.dumps(learned), encoding="utf-8")
        self.page_url = f"http://localhost:{self.port}/"

    def rows(self, rows: list[dict]) -> None:
        (self.script.parent / "rows.json").write_text(json.dumps(rows), encoding="utf-8")
        self.httpd.hub.queue_order.stale()

    def steps(self, source: str, name: str) -> list[dict]:
        return [{"width": width, "height": height, "url": f"{self.page_url}?{width}#rules", "probe": probe(source), "shot": str(OUT / f"chromium-{width}-{name}.png")}
                for width, height in ((1366, 768), (390, 844))]

    def test_the_controls_table_shows_learned_override_effective_and_source_and_an_override_signs_with_its_duration(self):
        for found in self.drive(self.steps(TABLE, "queue-table"), self.authenticator())["results"]:
            self.assertNotIn("error", found, found)
            self.assertIn("subkind", found["cells"][-1])
            self.assertEqual(found["symbols"][:1], ["override"])
            self.assertTrue(found["history"])
            self.assertEqual(found["overrides"], ["o3"])
            self.assertEqual(found["signs"], [[["overrides", "set", "test/e2e", "--ram", "20", "--hours", "4"]]])
            self.assertFalse(found["wide"])

    def test_the_job_sheet_has_sliders_a_scope_switch_and_one_apply_for_two_staged_values(self):
        for found in self.drive(self.steps(CARD, "queue-card"), self.authenticator())["results"]:
            self.assertNotIn("error", found, found)
            self.assertTrue(found["fits"])
            self.assertEqual(found["sliders"], ["cpu", "ram", "disk", "cores_min", "cores_max"])
            self.assertEqual(found["scope"], "subkind")
            self.assertEqual([found["cores"], found["coreRange"]], ["Cores – of 20", ["1", "20"]])
            self.assertEqual(found["label"], "Apply (3)")
            self.assertEqual(found["signs"], [[["overrides", "set", "test", "--job", "q-3", "--ram", "20", "--hours", "1"], ["overrides", "set", "test/e2e", "--cpu", "40", "--hours", "1"],
                                               ["overrides", "set", "test/e2e", "--cores-max", "16", "--hours", "1"]]])
            self.assertTrue(found["opened"])

    def test_two_selected_rows_start_now_under_one_passkey_and_leave_the_waiting_list(self):
        found = self.drive(self.steps(BATCH, "queue-batch")[:1], self.authenticator())["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual([action[:2] for action in found["actions"]], [["override", "Start now"], ["jump", "Jump to position 1"], ["barrier", "Barrier"]])
        self.assertTrue(all(not action[2] for action in found["actions"]))
        self.assertEqual(found["signs"], [[["override", "q-2", "q-3", "--mode", "flexible"]]])
        self.assertEqual([job["argv"] for job in queue_kit.queue_jobs(self)], [["override", "q-2", "q-3", "--mode", "flexible"]])
        self.rows([{**row, "status": "active", "position": "run"} if row["id"] in ("q-2", "q-3") else row for row in queue_kit.waiting_rows()])
        for left in self.drive(self.steps(LEFT, "queue-batch-started"), None)["results"]:
            self.assertEqual(left["waiting"], ["q-4"])


if __name__ == "__main__":
    unittest.main()
