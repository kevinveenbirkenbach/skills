from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import hub_e2e_kit as base
from hub_case import HubCase
from hub_support import iso

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-bubble-faces-shots")))
WIDTH, HEIGHT = 1366, 768
CUE = "front"
SPEAKERS = ("Skills session", "Stage", "Docs")
SAID = "disk almost full on the build host so rotate the logs and retry the gate before the next push"
SILENT = """() => {
  try {
    localStorage.setItem("kvb-orchestrator.radio", JSON.stringify({mode: "silence", classes: ["mayday", "security"], muted: []}));
  } catch (error) {
    return;
  }
}"""
GAP = """
  const gapOf = (node) => {
    const circle = node.querySelector(":scope > circle");
    const fit = node.querySelector(":scope > .face-fit");
    const face = fit ? fit.getBoundingClientRect().width / 2 / node.getScreenCTM().a : null;
    return fit && !node.classList.contains("speaking") ? {face: node.dataset.face, cls: node.getAttribute("class"), gap: Number(circle.getAttribute("r")) - parseFloat(getComputedStyle(circle).strokeWidth) / 2 - face} : null;
  };
"""
SPAWN = """@GAP@
  const agentChart = () => document.querySelector('#main svg.ancestry[aria-label="Ancestry: operator, chair, sessions, subagents"]');
  const agentNodes = () => all("g.ancestry-node", agentChart()).map((node) => {
    const art = node.querySelector(".face-art");
    return {agent: node.dataset.agent, kind: node.dataset.kind, face: node.dataset.face || null, r: Number(node.querySelector("circle").getAttribute("r")), art: art ? art.innerHTML : null, gap: gapOf(node)};
  });
"""
SPAWN_ON = """(async () => {@HELPERS@@SPAWN@
  const ready = await until(() => agentChart() && agentChart().querySelector('g.ancestry-node[data-kind="twig"]'), 10000);
  if (!ready) {
    return {error: "no agent ancestry", main: (text(document.getElementById("main")) || "").slice(0, 300)};
  }
  agentChart().scrollIntoView({block: "center"});
  await sleep(300);
  return {nodes: agentNodes()};
})()"""
GRAPH = """(async () => {@HELPERS@@GAP@
  await until(() => all("#main svg.chart .node[data-face] .face-art").length, 8000);
  const faced = all("#main svg.chart .node[data-face]");
  return {faces: Object.fromEntries(faced.map((node) => [node.dataset.face, node.querySelector(".face-art").innerHTML])), gaps: faced.map(gapOf)};
})()"""
SPAWN_OFF = """(async () => {@HELPERS@@SPAWN@
  await until(() => agentChart(), 8000);
  const box = document.querySelector('#page-tools input[data-look="faces"]');
  if (!box) {
    return {error: "no faces switch"};
  }
  box.click();
  const plain = await until(() => agentChart() && agentChart().querySelector("g.ancestry-node") && !agentChart().querySelector(".face-art"), 6000);
  agentChart().scrollIntoView({block: "center"});
  await sleep(300);
  return {switched: Boolean(plain), checked: box.checked, nodes: agentNodes()};
})()"""
FRONT = """
  const bubbles = () => all("#bubbles .speech-bubble:not(.leaving)");
  const speaker = () => bubbles().find((node) => node.dataset.state === "speaking") || null;
  const ring = () => all("#bubbles .orbit-face:not(.leaving)").map((node) => [node.dataset.who, node.dataset.front]).sort();
  const scene = (name) => ({scene: name, speaker: speaker().dataset.who, bubbles: bubbles().map((node) => [node.dataset.who, node.dataset.state, node.dataset.anchored]), ring: ring()});
"""
SAME = """(async () => {@HELPERS@@FRONT@
  await screenShown(8000);
  await sleep(800);
  await fetch("/api/tts", {method: "POST", headers: {"X-Kvb-Orchestrator": "1", "Content-Type": "application/json"}, body: JSON.stringify({text: "@CUE@", voice: ""}), cache: "no-store"});
  if (!(await until(() => ring().length === 3 && speaker(), 30000))) {
    return {error: "no orbit", shown: bubbles().map((node) => [node.dataset.who, node.dataset.state]), ring: ring()};
  }
  window.e2eFirst = speaker().dataset.who;
  await sleep(800);
  return scene("same");
})()"""
NEXT = """(async () => {@HELPERS@@FRONT@
  const changed = await until(() => speaker() && speaker().dataset.who !== window.e2eFirst && !document.querySelector("#bubbles .speech-bubble.leaving"), 25000);
  if (!changed) {
    return {error: "the speaker did not change", shown: bubbles().map((node) => [node.dataset.who, node.dataset.state])};
  }
  return {...scene("next"), first: window.e2eFirst};
})()"""


def probe(template: str) -> str:
    return template.replace("@HELPERS@", base.HELPERS).replace("@SPAWN@", SPAWN).replace("@GAP@", GAP).replace("@FRONT@", FRONT).replace("@CUE@", CUE)


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestHubBubbleFrontAndSpawnFaces(HubCase):
    drive = base.OrchestratorE2ECase.drive
    subagents = base.OrchestratorE2ECase.subagents

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = time.time()
        self.claim("s1", "Skills session")
        self.write_council({
            "work/s2/claim.json": {"office": "work/s2", "session": "s2", "runtime": "claude", "name": "Stage", "since": iso(now - 7200), "beat": now - 60, "work": "x"},
            "chair/claim.json": {"office": "chair", "session": "s1", "runtime": "claude", "name": "Skills session", "since": iso(now - 7200), "beat": now, "work": "allocate"},
        })
        self.subagents(now)
        hub = self.httpd.hub
        hub.settings.put({**hub.settings.get(), "bubbles": True}, hub.settings.get())

        def synthesize(body: bytes, admit: Callable[[str], None]) -> bytes:
            if json.loads(body)["text"] == CUE:
                rows = [{"ts": time.time(), "from": name, "to": [], "text": f"{name}: {SAID}, {SAID}", "class": "security", "v": 2} for name in SPEAKERS]
                with (self.council / "news.jsonl").open("a", encoding="utf-8") as handle:
                    handle.write(self.jsonl(rows))
            return base.tone(1, 8000)

        patch = mock.patch.object(hub.speech, "synthesize", synthesize)
        patch.start()
        self.addCleanup(patch.stop)
        self.base = f"http://{self.host}/"

    def steps(self) -> list[dict]:
        shot = str(OUT / f"chromium-{WIDTH}")
        page = {"width": WIDTH, "height": HEIGHT}
        return [
            {**page, "url": f"{self.base}?faces#agents/tree", "wait": 1200, "probe": probe(SPAWN_ON), "shot": f"{shot}-spawn-faces-on.png"},
            {**page, "url": f"{self.base}?graph#agents/orbit", "wait": 1200, "probe": probe(GRAPH), "shot": None},
            {**page, "url": f"{self.base}?plain#agents/tree", "wait": 1200, "probe": probe(SPAWN_OFF), "shot": f"{shot}-spawn-faces-off.png"},
            {**page, "url": f"{self.base}?bubbles#stream", "wait": 1200, "probe": probe(SAME), "shot": f"{shot}-bubbles-orbit.png"},
            {**page, "url": None, "wait": 0, "probe": probe(NEXT), "shot": f"{shot}-bubbles-next-speaker.png"},
        ]

    def check(self, data: dict) -> None:
        faces_on, graph, faces_off, same, following = data["results"]
        for found in data["results"]:
            self.assertNotIn("error", found, found)
        nodes = {node["agent"]: node for node in faces_on["nodes"]}
        faced = {agent for agent, node in nodes.items() if node["art"]}
        self.assertEqual({nodes[agent]["kind"] for agent in faced}, {"operator", "chair", "session"}, faces_on)
        self.assertTrue({"s1", "s2"} <= faced, faces_on)
        for agent, node in nodes.items():
            with self.subTest(agent=agent):
                self.assertEqual((node["face"], node["r"]), (agent, 13) if agent in faced else (None, 9))
        shared = faced & set(graph["faces"])
        self.assertTrue({"s1", "s2"} <= shared, graph)
        for agent in shared:
            with self.subTest(agent=agent):
                self.assertEqual(nodes[agent]["art"], graph["faces"][agent])
        gaps = [found for found in [*(node["gap"] for node in faces_on["nodes"]), *graph["gaps"]] if found]
        self.assertTrue(any("k-operator" in found["cls"] for found in gaps), gaps)
        for found in gaps:
            with self.subTest(stroke=found["cls"], face=found["face"]):
                self.assertTrue(-0.25 <= found["gap"] <= 0.5, found)
        self.assertEqual((faces_off["switched"], faces_off["checked"]), (True, False), faces_off)
        self.assertEqual({(node["art"], node["face"], node["r"]) for node in faces_off["nodes"]}, {(None, None, 9)})
        self.assertEqual(len(faces_off["nodes"]), len(faces_on["nodes"]))
        for scene in (same, following):
            with self.subTest(scene=scene["scene"]):
                self.assertEqual(scene["bubbles"], [[scene["speaker"], "speaking", "true"]], scene)
                self.assertEqual([who for who, front in scene["ring"] if front == "true"], [scene["speaker"]], scene)
        self.assertEqual(len(same["ring"]), 3, same)
        self.assertNotEqual(following["speaker"], following["first"])

    def test_chromium_shows_only_the_speakers_bubble_at_the_front_of_the_ring_and_draws_faces_in_the_spawn_ancestry(self):
        data = self.drive(self.steps(), None, init=SILENT)
        (OUT / "chromium-bubble-faces.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        self.check(data)


if __name__ == "__main__":
    unittest.main()
