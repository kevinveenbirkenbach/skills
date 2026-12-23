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
from hub_case import HubCase
from kvb_orchestrator import flows

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-218-shots")))
FILES = ["app.py", "README.md"]
SHARED = """
  const posts = [];
  const send = window.fetch.bind(window);
  window.fetch = (path, init) => {
    if (init && init.method === "POST" && String(path).startsWith("/api/flows")) {
      posts.push(String(path));
    }
    return send(path, init);
  };
  const button = await until(() => document.querySelector('.art-kinds button[data-kind="flows"]'), 10000);
  if (!button) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  button.click();
  const canvas = await until(() => document.querySelector("#main .flow-canvas .flow-node") ? document.querySelector("#main .flow-canvas") : null, 10000);
  if (!canvas) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  const nodeOf = (name) => all("#main .flow-node").find((node) => node.dataset.branch === name) || null;
  const shown = () => ({
    pressed: document.querySelector('.art-kinds [aria-pressed="true"]').dataset.kind,
    stored: JSON.parse(localStorage.getItem("artifacts-kind")),
    nodes: all("#main .flow-node").map((node) => [node.dataset.branch, Math.round(node.offsetLeft), all(".light", node).length]),
    edges: all("#main .flow-edge").map((edge) => [edge.dataset.result, edge.dataset.tone, getComputedStyle(edge.querySelector(".flow-line")).stroke]),
    form: Boolean(document.querySelector("#main form.flow-add select[name=from]")),
    wide: document.documentElement.scrollWidth > window.innerWidth + 1,
  });
  const redFiles = async () => {
    const badge = document.querySelector("#main .flow-files");
    const full = badge ? badge.dataset.full : null;
    badge.click();
    const list = await until(() => document.querySelector("#sheet:not([hidden]) .flow-file-list"), 4000);
    const files = list ? all("li", list).map(text) : [];
    const actions = all("#sheet .flow-actions button").map(name);
    document.querySelector("#sheet .sheet-head button").click();
    await sleep(400);
    return {full, files, actions};
  };
  const toastWith = (words) => until(() => all("#toasts .toast").map(text).find((entry) => entry.includes(words)), 15000);
"""
WIDE = """(async () => {@HELPERS@@SHARED@
  const before = shown();
  const red = await redFiles();
  const drag = async (from, to) => {
    const source = nodeOf(from);
    const target = nodeOf(to);
    source.scrollIntoView({block: "center", inline: "center"});
    await sleep(200);
    const at = (node) => {
      const box = node.getBoundingClientRect();
      return {clientX: box.left + box.width / 2, clientY: box.top + box.height / 2};
    };
    const pointer = {bubbles: true, cancelable: true, pointerId: 1, pointerType: "mouse", isPrimary: true, button: 0};
    source.dispatchEvent(new PointerEvent("pointerdown", {...pointer, ...at(source), buttons: 1}));
    target.dispatchEvent(new PointerEvent("pointermove", {...pointer, ...at(target), buttons: 1}));
    const drop = target.getAttribute("data-drop");
    target.dispatchEvent(new PointerEvent("pointerup", {...pointer, ...at(target), buttons: 0}));
    return drop;
  };
  const refusedDrop = await drag("feature/open", "chore/ancestor-local");
  const refused = await toastWith("closes a cycle");
  const refusedPosts = posts.slice();
  const addedDrop = await drag("fix/remote-merged", "feature/open");
  const added = await toastWith("Add edge: fix/remote-merged → feature/open:");
  await until(() => all("#main .flow-edge").length === before.edges.length + 1, 8000);
  return {before, red, refusedDrop, refused, refusedPosts, addedDrop, added, posts, after: shown()};
})()"""
NARROW = """(async () => {@HELPERS@@SHARED@
  const before = shown();
  const red = await redFiles();
  const form = document.querySelector("#main form.flow-add");
  const pick = (field, value) => {
    const select = form.querySelector(`select[name=${field}]`);
    select.value = value;
    select.dispatchEvent(new Event("change", {bubbles: true}));
  };
  pick("from", "fix/remote-merged");
  pick("to", "chore/ancestor-local");
  form.querySelector("button[type=submit]").click();
  const added = await toastWith("Add edge: fix/remote-merged → chore/ancestor-local:");
  return {before, red, added, posts, after: shown()};
})()"""


def probe(body: str) -> str:
    return body.replace("@HELPERS@", base.HELPERS).replace("@SHARED@", SHARED)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestArtifactsFlow(HubCase):
    drive = base.OrchestratorE2ECase.drive
    authenticator = base.OrchestratorE2ECase.authenticator

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        root = self.write_fixture("branch-tree-tokenless.json")
        self.repo = f"{root}/repos/github.com/anon/web"
        hub = self.httpd.hub
        now = time.time()
        merged = hub.flows.add(flows.NewEdge(self.repo, "chore/ancestor-local", "main", "operator", None, now))
        conflict = hub.flows.add(flows.NewEdge(self.repo, "main", "feature/open", "operator", None, now))
        hub.flows.record(flows.Run(merged["id"], "merged", "", [], 1, None, now))
        hub.flows.record(flows.Run(conflict["id"], "conflict", "merge conflict", FILES, 2, "aaaa bbbb", now))

    def edges(self) -> list[tuple[str, str]]:
        return [(edge["from"], edge["to"]) for edge in self.httpd.hub.flows.listed()]

    def check_shown(self, found: dict) -> None:
        self.assertNotIn("error", found, found)
        before = found["before"]
        self.assertEqual((before["pressed"], before["stored"], before["form"], before["wide"]), ("flows", "flows", True, False), found)
        places = {name: left for name, left, _ in before["nodes"]}
        self.assertLess(places["chore/ancestor-local"], places["main"], before)
        self.assertLess(places["main"], places["feature/open"], before)
        self.assertTrue(all(lights == 4 for _, _, lights in before["nodes"]), before)
        self.assertEqual(sorted((result, tone) for result, tone, _ in before["edges"]), [("conflict", "bad"), ("merged", "ok")], before)
        self.assertEqual(len({stroke for _, _, stroke in before["edges"]}), 2, before)
        self.assertEqual(found["red"]["files"], FILES, found)
        self.assertTrue(found["red"]["full"].endswith("\n".join(FILES)), found)
        self.assertEqual(found["red"]["actions"], ["Run now", "Remove"], found)

    def test_chromium_at_1366_draws_the_flow_refuses_a_cycle_unsigned_and_adds_a_dragged_edge_signed(self):
        step = {"width": 1366, "height": 900, "url": f"http://localhost:{self.port}/#artifacts/tree", "wait": 1500, "probe": probe(WIDE), "shot": str(OUT / "chromium-artifacts-flow-1366.png")}
        data = self.drive([step], self.authenticator())
        (OUT / "chromium-artifacts-flow-1366.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.check_shown(found)
        self.assertEqual(found["refusedDrop"], "refused", found)
        self.assertTrue(found["refused"], found)
        self.assertEqual(found["refusedPosts"], ["/api/flows/sign"], found)
        self.assertEqual(found["addedDrop"], "ok", found)
        self.assertTrue(found["added"], found)
        self.assertEqual(found["posts"], ["/api/flows/sign", "/api/flows/sign", "/api/flows"], found)
        self.assertEqual(len(found["after"]["edges"]), 3, found)
        self.assertIn(("fix/remote-merged", "feature/open"), self.edges())
        self.assertNotIn(("feature/open", "chore/ancestor-local"), self.edges())

    def test_chromium_at_390_shows_the_flow_and_adds_an_edge_through_the_form(self):
        step = {"width": 390, "height": 844, "url": f"http://localhost:{self.port}/#artifacts/tree", "wait": 1500, "probe": probe(NARROW), "shot": str(OUT / "chromium-artifacts-flow-390.png")}
        data = self.drive([step], self.authenticator())
        (OUT / "chromium-artifacts-flow-390.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.check_shown(found)
        self.assertTrue(found["added"], found)
        self.assertEqual(found["posts"], ["/api/flows/sign", "/api/flows"], found)
        self.assertFalse(found["after"]["wide"], found)
        self.assertIn(("fix/remote-merged", "chore/ancestor-local"), self.edges())


if __name__ == "__main__":
    unittest.main()
