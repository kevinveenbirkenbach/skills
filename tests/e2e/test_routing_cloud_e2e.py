from __future__ import annotations

import datetime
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
from hub_case import HubCase
from hub_support import iso

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-341-shots")))
URL = "https://claude.ai/code/session_01e2e"
AGENT = "Skills session"
AUDIT = """(async () => {@HELPERS@
  if (!(await controlsTab("rules/routing"))) return {error: "no routing leaf"};
  const panel = () => document.querySelector("#main .routing-audit");
  if (!(await until(panel, 8000))) return {error: "no routing audit"};
  const counts = (label) => Object.fromEntries([...panel().querySelectorAll(`table.routing-counts[aria-label="${label}"] tbody tr`)].map((row) => [row.dataset.count, Number(row.querySelector("td").textContent)]));
  const lines = () => [...panel().querySelectorAll("table.routing-audit-lines tbody tr")].map((row) => ({where: row.dataset.where, rule: row.querySelector("a.routing-audit-rule").dataset.rule, why: row.children[6].textContent}));
  const range = panel().querySelector('select[name="audit-range"]');
  range.value = "24h";
  range.dispatchEvent(new Event("change"));
  const day = {where: counts("Where"), rules: counts("Rule"), lines: lines()};
  range.value = "all";
  range.dispatchEvent(new Event("change"));
  const every = {where: counts("Where"), rules: counts("Rule"), lines: lines()};
  const link = [...panel().querySelectorAll("a.routing-audit-rule")].find((node) => node.dataset.rule === "inventories/**");
  link.click();
  await until(() => (document.activeElement.name || "").startsWith("secret-rule-"), 4000);
  await sleep(300);
  const focused = document.activeElement;
  return {day, all: every, focused: {name: focused.name || "", value: focused.value || ""}, wide: document.documentElement.scrollWidth > innerWidth + 1};
})()""".replace("@HELPERS@", base.HELPERS)
PLATE = """(async () => {@HELPERS@
  await screenShown(8000);
  const holder = await until(() => document.querySelector("#main .org-holder"), 8000);
  if (!holder) return {error: "no organigram holder"};
  holder.click();
  const plate = await until(() => document.querySelector("#popup .popup-head .agent-avatar[data-cloud] > a.cloud-plate"), 8000);
  if (!plate) return {error: "no cloud plate", head: text(document.querySelector("#popup .popup-head"))};
  const [face, mark] = [plate.parentElement.querySelector(".avatar"), plate].map((node) => node.getBoundingClientRect());
  return {href: plate.getAttribute("href"), target: plate.getAttribute("target"), rel: plate.getAttribute("rel"), label: plate.getAttribute("aria-label"),
    glyph: Boolean(plate.querySelector("svg use[href='#bi-cloud']")), drawn: mark.width > 0 && mark.height > 0, over: mark.right <= face.right + 1 && mark.bottom <= face.bottom + 1};
})()""".replace("@HELPERS@", base.HELPERS)


def stamp(seconds_ago: float) -> str:
    return datetime.datetime.fromtimestamp(time.time() - seconds_ago, datetime.UTC).isoformat(timespec="seconds")


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestRoutingAudit(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def test_chromium_counts_per_where_and_rule_for_the_chosen_range_and_links_each_line_to_its_rule(self):
        OUT.mkdir(parents=True, exist_ok=True)
        lines = [
            {"kind": "decision", "time": stamp(600), "task": "t1", "harness": "claude-code", "class": "lookup", "where": "local", "rule": "inventories/**", "file": "inventories/x.yml", "session": "s1"},
            {"kind": "decision", "time": stamp(300), "task": "t2", "harness": "claude-code", "class": "lookup", "where": "cloud", "rule": "default", "start": "agent", "session": "s1"},
            {"kind": "decision", "time": stamp(200), "task": "t3", "harness": "claude-code", "class": "verify", "where": "local", "scan": "token-prefix", "file": "app/config.py", "session": "s1"},
            {"kind": "decision", "time": stamp(3 * 86400), "task": "t4", "harness": "codex", "class": "lookup", "where": "local", "rule": "smoke:codex", "session": "s1"},
        ]
        (self.council / "routing.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
        step = {"width": 1366, "height": 900, "url": f"http://localhost:{self.port}/?audit#rules", "wait": 1500, "probe": AUDIT, "shot": str(OUT / "chromium-routing-audit.png")}
        data = self.drive([step], self.authenticator())
        (OUT / "chromium-routing-audit.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found["day"]["where"], {"local": 2, "cloud": 1})
        self.assertEqual(found["day"]["rules"], {"inventories/**": 1, "default": 1, "scan token-prefix": 1})
        self.assertEqual(found["all"]["where"], {"local": 3, "cloud": 1})
        self.assertEqual([line["rule"] for line in found["all"]["lines"]], ["scan token-prefix", "default", "inventories/**", "smoke:codex"])
        self.assertTrue(all(line["why"] for line in found["all"]["lines"]), found["all"]["lines"])
        self.assertTrue(found["focused"]["name"].startswith("secret-rule-"), found["focused"])
        self.assertEqual(found["focused"]["value"], "inventories/**")
        self.assertFalse(found["wide"], found)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestCloudPlate(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        self.write_council({"chair/claim.json": {"office": "chair", "session": "s1", "runtime": "claude", "name": AGENT, "since": iso(now - 7200), "beat": now - 30, "work": "allocate"}})
        line = {"kind": "session", "time": stamp(60), "task": "t1", "agent": AGENT, "url": URL, "open": True, "session": "s0"}
        (self.council / "routing.jsonl").write_text(json.dumps(line) + "\n", encoding="utf-8")

    def test_chromium_draws_the_cloud_plate_on_the_remote_agents_avatar_linking_its_session(self):
        step = {"width": 1440, "height": 900, "url": f"http://{self.host}/?plate#agents/hierarchy", "wait": 1500, "probe": PLATE, "shot": str(OUT / "chromium-cloud-plate.png")}
        data = self.drive([step], None)
        (OUT / "chromium-cloud-plate.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual(data["errors"], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual((found["href"], found["target"], found["rel"]), (URL, "_blank", "noopener noreferrer"))
        self.assertEqual(found["label"], f"{AGENT.removesuffix(' session')} runs in a cloud session")
        self.assertTrue(found["glyph"] and found["drawn"] and found["over"], found)


if __name__ == "__main__":
    unittest.main()
