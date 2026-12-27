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
from hub_support import iso

OUT = Path(os.environ.get("E2E_OUT", str(Path(tempfile.gettempdir()) / "hub-201-tasks-glow-shots")))
GLOWS = """(async () => {@HELPERS@
  const box = await until(() => {
    const found = document.querySelector("#main .graph3d");
    return found && found.querySelector("canvas") && found.dataset.glows !== undefined ? found : null;
  }, 15000);
  if (!box) {
    return {error: text(document.getElementById("main")).slice(0, 300)};
  }
  return {glows: Number(box.dataset.glows), wide: document.documentElement.scrollWidth > innerWidth + 1};
})()"""
PULSE = """(async () => {@HELPERS@
  const nodeOf = (graph, id) => graph.graphData().nodes.find((entry) => entry.id === id) || null;
  const halosOf = (node) => {
    const found = [];
    if (node && node.__threeObj) {
      node.__threeObj.traverse((part) => {
        if (part.isSprite && part.userData && part.userData.size) {
          found.push(part);
        }
      });
    }
    return found;
  };
  const graph = await until(() => {
    const last = (window.e2eGraphs || []).at(-1);
    return last && halosOf(nodeOf(last, "work/busy")).length ? last : null;
  }, 15000);
  if (!graph) {
    return {error: "no halo on the running task", main: text(document.getElementById("main")).slice(0, 300)};
  }
  await sleep(300);
  const samples = [];
  for (let index = 0; index < 8; index += 1) {
    const [halo] = halosOf(nodeOf(graph, "work/busy"));
    samples.push(halo ? [Number((halo.scale.x / halo.userData.size).toFixed(4)), Number(halo.material.opacity.toFixed(4))] : null);
    await sleep(160);
  }
  return {
    halos: halosOf(nodeOf(graph, "work/busy")).length, samples, plain: ["work/done", "work/next"].map((id) => halosOf(nodeOf(graph, id)).length),
    glows: Number(document.querySelector("#main .graph3d").dataset.glows), calm: document.documentElement.classList.contains("calm"),
  };
})()"""


@unittest.skipUnless(shutil.which(os.environ.get("CHROMIUM", "chromium")), "no Chromium")
class TestTasksGlow(HubCase):
    drive = base.OrchestratorE2ECase.drive

    def setUp(self):
        super().setUp()
        OUT.mkdir(parents=True, exist_ok=True)
        now = int(time.time())
        self.write_council({
            "rasci.json": {
                "work/done": {"title": "Done", "branch": "master", "status": "done", "worker": "Skills", "start": iso(now - 20000), "end": iso(now - 9000), "updated": iso(now - 9000), "roles": {"Skills": "RA"}},
                "work/busy": {"title": "Busy", "branch": "master", "status": "running", "worker": "Stage", "start": iso(now - 15000), "updated": iso(now - 600), "roles": {"Stage": "RA"}},
                "work/next": {"title": "Next", "branch": "master", "status": "queued", "roles": {"Stage": "R"}},
            },
        })
        self.base = f"http://{self.host}/"

    def test_chromium_only_the_running_task_glows_in_the_tasks_3d_view(self):
        steps = [{"width": 1366, "height": 768, "url": f"{self.base}#tasks/3d", "wait": 1500, "probe": GLOWS.replace("@HELPERS@", base.HELPERS), "shot": str(OUT / "chromium-1366-tasks-3d-glow.png")}]
        data = self.drive(steps, None)
        (OUT / "chromium-tasks-glow.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        found = data["results"][0]
        self.assertNotIn("error", found, found)
        self.assertEqual(found, {"glows": 1, "wide": False})

    def test_chromium_the_halo_breathes_in_size_and_brightness_and_stays_still_under_reduced_motion(self):
        probe = PULSE.replace("@HELPERS@", base.HELPERS)
        steps = [
            {"width": 1366, "height": 768, "url": f"{self.base}?moving#tasks/3d", "wait": 1500, "probe": probe, "shot": str(OUT / "chromium-1366-tasks-3d-pulse.png")},
            {"width": 1366, "height": 768, "url": f"{self.base}?calm#tasks/3d", "wait": 1500, "probe": probe, "shot": str(OUT / "chromium-1366-tasks-3d-calm.png"), "media": [{"name": "prefers-reduced-motion", "value": "reduce"}]},
        ]
        data = self.drive(steps, None, init=base.GRAPH_HOOK)
        (OUT / "chromium-tasks-pulse.json").write_text(json.dumps(data, indent=1), encoding="utf-8")
        self.assertEqual([error for error in data["errors"] if "/favicon.ico" not in error], [])
        moving, calm = data["results"]
        for found in (moving, calm):
            self.assertNotIn("error", found, found)
            self.assertEqual((found["halos"], found["glows"], found["plain"]), (1, 1, [0, 0]), found)
            self.assertNotIn(None, found["samples"], found)
        self.assertFalse(moving["calm"], moving)
        self.assertGreaterEqual(len({scale for scale, _ in moving["samples"]}), 3, moving)
        self.assertGreaterEqual(len({opacity for _, opacity in moving["samples"]}), 3, moving)
        self.assertTrue(calm["calm"], calm)
        self.assertEqual(len({tuple(sample) for sample in calm["samples"]}), 1, calm)
        self.assertEqual(calm["samples"][0][0], 1.0, calm)


if __name__ == "__main__":
    unittest.main()
