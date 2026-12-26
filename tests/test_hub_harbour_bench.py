from __future__ import annotations

import functools
import json
import subprocess
import unittest

from harbour_support import LAYOUT
from hub_support import HUB

TEMPLATES = HUB / "templates"
HARBOUR = TEMPLATES / "harbour"
SOURCES = [TEMPLATES / "queuetab.js", HARBOUR / "scene" / "model.js", HARBOUR / "scene" / "layout.js", HARBOUR / "scene" / "sprites.json", HARBOUR / "rest" / "bench.js"]
PROBE = LAYOUT + r"""
const fs = require("fs");
const [tabPath, modelPath, layoutPath, spritesPath, benchPath] = process.argv.slice(1);
global.QueueTab = require(tabPath);
const M = require(modelPath);
global.HarbourModel = M;
const L = harbourLayout(layoutPath);
const B = require(benchPath);
const table = JSON.parse(fs.readFileSync(spritesPath, "utf8"));
const state = {
  graph: {everyone: [{id: "s-ann", kind: "session", label: "Ann"}, {id: "s-bob", kind: "session", label: "Bob"}]},
  presence: {"s-ann": "working", "s-bob": "working"},
  tasks: [{task: "t1", worker: "Ann", repo: "alpha", kind: "task", title: "Boards", workdir: "/w/alpha-1"}, {task: "t2", worker: "Bob", repo: "alpha", kind: "task", title: "Other", workdir: "/w/alpha-2"}],
  reviews: [
    {id: "r2", worktree: "/w/alpha-1", files: {"b.py": {old: "a\nb\nc", new: "a\nB\nc\nd"}, "a.py": {old: null, new: "x\n".repeat(50)}}},
    {id: "r1", worktree: "/elsewhere", files: {"z.py": {old: "q", new: "r"}}},
    {id: "r0", worktree: "/w/alpha-2", files: null},
  ],
  queue_jobs: [],
};
const harbour = {repos: ["alpha"], memory: "ok"};
const model = M.build({state, harbour});
const extras = [{id: "bench", entities: (one, scene) => B.entities(one, scene, table)}, {id: "bench", sprites: (one, scene) => B.sprites(one, scene, table)}];
const attempt = (call) => {
  try {
    return call();
  } catch (error) {
    return String(error.message);
  }
};
const scene = attempt(() => L.place(model, table, {}, extras));
const out = {thrown: typeof scene === "string" ? scene : null};
if (!out.thrown) {
  out.entities = Object.fromEntries(scene.entities.filter((one) => /^(tools|diff):/.test(one.id)).map(({id, kind, label, box, owner, review, level}) => [id, {kind, label, box, owner, review: review || null, level}]));
  out.sprites = Object.fromEntries(["tools:s-ann", "diff:s-ann", "diff:s-bob"].map((id) => [id, scene.sprites.filter((one) => one.state === id).map((one) => one.sprite)]));
  out.shed = scene.piers[0].shed;
  const known = new Map([["s-ann", B.lit({rows: [{key: "Bash"}, {key: "Read"}, {key: "Zap"}]}, {rows: [{key: "kvb-code-clean"}]})]]);
  const toolOf = (name, key) => scene.sprites.find((one) => one.sprite === name && one.state === `tools:${key}`);
  out.looks = {lit: B.look(toolOf("tool-hammer", "s-ann"), known), dim: B.look(toolOf("tool-saw", "s-ann"), known), skills: B.look(toolOf("tool-square", "s-ann"), known),
    unread: B.look(toolOf("tool-hammer", "s-bob"), known), board: B.look(scene.sprites.find((one) => one.sprite === "tool-board"), known)};
}
out.workpieces = Object.fromEntries(model.workers.map((one) => [one.key, one.workpiece]));
out.lit = {some: [...B.lit({rows: [{key: "Bash"}, {key: "Read"}, {key: "Zap"}]}, {rows: [{key: "kvb-code-clean"}]}).lit].sort(), none: [...B.lit(null, {rows: []}).lit]};
out.queries = B.queries("Ann", 10000);
out.stranger = attempt(() => L.place(model, table, {}, [{id: "offer", sprites: () => [{id: "offer/tool-saw", sprite: "tool-saw", state: "tools:s-nobody", entity: null, x: 0, y: 0, w: 1, h: 1, depth: 4, face: null}]}]));
process.stdout.write(JSON.stringify(out));
"""


@functools.cache
def probed() -> dict:
    done = subprocess.run(["node", "-e", PROBE, *map(str, SOURCES)], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)


def inside(inner: dict, outer: dict) -> bool:
    return outer["x"] <= inner["x"] and inner["x"] + inner["w"] <= outer["x"] + outer["w"] and outer["y"] <= inner["y"] and inner["y"] + inner["h"] <= outer["y"] + outer["h"]


class TestHarbourBench(unittest.TestCase):
    def setUp(self):
        self.data = probed()

    def test_every_bench_sprite_is_bound_and_a_tool_of_a_stranger_is_refused(self):
        self.assertIsNone(self.data["thrown"])
        self.assertIn("unbound harbour sprites", self.data["stranger"])

    def test_every_bench_has_a_tool_board_on_its_shed_wall_with_every_tool(self):
        entities = self.data["entities"]
        for key in ("s-ann", "s-bob"):
            with self.subTest(key=key):
                board = entities[f"tools:{key}"]
                self.assertEqual((board["kind"], board["owner"], board["level"]), ("bench", f"agent:{key}", 2))
                self.assertTrue(inside(board["box"], self.data["shed"]), board)
        self.assertEqual(self.data["sprites"]["tools:s-ann"], ["tool-board", "tool-saw", "tool-hammer", "tool-spyglass", "tool-compass", "tool-quill", "tool-horn", "tool-lantern", "tool-square"])

    def test_the_workpiece_is_the_pending_review_of_the_agents_worktree_one_board_per_file_long_for_a_big_change(self):
        found = self.data["workpieces"]
        self.assertEqual(found["s-ann"], {"id": "r2", "boards": [{"path": "a.py", "added": 51, "removed": 0}, {"path": "b.py", "added": 2, "removed": 1}]})
        self.assertIsNone(found["s-bob"])
        piece = self.data["entities"]["diff:s-ann"]
        self.assertEqual((piece["kind"], piece["label"], piece["review"], piece["level"]), ("bench", "Workpiece: 2 files · +53 −1", "r2", 3))
        self.assertEqual(self.data["sprites"]["diff:s-ann"], ["board-long", "board-short"])
        self.assertEqual(self.data["sprites"]["diff:s-bob"], [])
        self.assertNotIn("diff:s-bob", self.data["entities"])

    def test_the_tool_board_lights_the_tools_and_skills_used_and_dims_the_rest_without_asking_for_frames(self):
        self.assertEqual(self.data["lit"], {"some": ["tool-hammer", "tool-spyglass", "tool-square"], "none": []})
        looks = self.data["looks"]
        dim = {"alpha": 0.25, "still": True}
        self.assertEqual(looks, {"lit": None, "dim": dim, "skills": None, "unread": dim, "board": None})

    def test_the_usage_queries_ask_for_the_last_hour_of_one_agent_by_tool_and_by_skill(self):
        self.assertEqual(self.data["queries"], ["/api/usage?group=tool&since=6400&agent=Ann", "/api/usage?group=skill&since=6400&agent=Ann"])


if __name__ == "__main__":
    unittest.main()
