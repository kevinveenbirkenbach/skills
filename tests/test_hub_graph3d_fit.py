from __future__ import annotations

import json
import subprocess
import unittest

from hub_support import HUB

GRAPH3D = HUB / "templates" / "graph3d"
PARTS = ("page.js", "sprites.js")
PROBE = r"""
const vm = require("vm");
const frames = [];
const timers = [];
const made = {fits: [], hooks: {}, data: {nodes: [], links: []}, pending: null, running: false, rendered: false};
const graph = new Proxy({}, {get(_, key) {
  if (typeof key !== "string") {
    return undefined;
  }
  if (key === "graphData") {
    return (...args) => {
      if (!args.length) {
        return made.data;
      }
      const next = args[0];
      made.pending = next;
      timers.push(() => {
        for (const node of next.nodes) {
          Object.assign(node, {x: node.x ?? 0, y: node.y ?? 0, z: Number.isFinite(node.fz) ? node.fz : 0, vx: 0});
        }
        Object.assign(made, {data: next, pending: null, running: true, rendered: false});
      });
      return graph;
    };
  }
  if (key === "width" || key === "height") {
    return (...args) => (args.length ? graph : {width: 1000, height: 700}[key]);
  }
  if (key === "zoomToFit") {
    return () => {
      made.fits.push({applied: made.pending === null && made.rendered, depth: Math.max(...made.data.nodes.map((node) => node.z))});
      return graph;
    };
  }
  if (key === "controls") {
    return () => ({addEventListener: () => null});
  }
  if (key.startsWith("on")) {
    return (hook) => {
      made.hooks[key] = hook;
      return graph;
    };
  }
  return (...args) => (args.length ? graph : () => null);
}});
const element = (tag, attrs) => ({tag, attrs: attrs || {}, clientWidth: 1000, clientHeight: 700, dataset: {}});
const host = {isConnected: true, children: [], replaceChildren(...kids) { this.children = kids; }, querySelector() { return this.children.find((kid) => kid.attrs.class === "graph3d"); }};
const context = vm.createContext({
  window: {requestAnimationFrame: (run) => frames.push(run), cancelAnimationFrame: () => null, getComputedStyle: () => ({getPropertyValue: () => ""})},
  document: {documentElement: {}}, ResizeObserver: class { observe() {} disconnect() {} }, calm: {matches: false}, ui: {screen: "tasks"},
  space: {views: {graph: {axis: "none"}}}, setView: (key, value) => { context.space.views[key] = value; }, h: element,
  taskModel3d: () => ({nodes: [{id: "a", kind: "task", label: "a", depth: 0, ts: 1}, {id: "b", kind: "task", label: "b", depth: 0, ts: 2}], links: []}),
});
vm.runInContext(process.argv[1], context);
vm.runInContext("g3.lib = Promise.resolve(() => () => GRAPH); g3.three = Promise.resolve(null);", Object.assign(context, {GRAPH: graph}));
const frame = () => {
  frames.splice(0).forEach((run) => run(0));
  if (made.running) {
    made.hooks.onEngineTick();
    made.rendered = true;
  }
};
const settle = () => {
  frame();
  timers.splice(0).forEach((run) => run());
  frame();
  frame();
};
(async () => {
  await vm.runInContext('stage3d("tasks", HOST)', Object.assign(context, {HOST: host}));
  settle();
  made.hooks.onEngineStop();
  made.fits = [];
  vm.runInContext('chooseLayout("tasks", "time", {querySelectorAll: () => []})', context);
  await new Promise((done) => setImmediate(done));
  settle();
  console.log(JSON.stringify({fits: made.fits, depth: vm.runInContext("TIME_DEPTH", context)}));
})();
"""


def graph3d_source() -> str:
    return "\n".join((GRAPH3D / part).read_text(encoding="utf-8") for part in PARTS)


def probed(source: str) -> dict:
    done = subprocess.run(["node", "-e", PROBE, source], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-4000:])
    return json.loads(done.stdout)


def broken(old: str, new: str) -> list[bool]:
    source = graph3d_source()
    if old not in source:
        raise AssertionError(f"{old!r} not found in {GRAPH3D}")
    return [fit["applied"] for fit in probed(source.replace(old, new))["fits"]]


class TestGraph3dFit(unittest.TestCase):
    def test_a_layout_switch_fits_the_camera_once_the_graph_drew_the_new_layout(self):
        data = probed(graph3d_source())
        self.assertEqual(data["fits"], [{"applied": True, "depth": data["depth"] / 2}])

    def test_negative_control_a_fit_on_the_next_frame_after_the_switch_sees_the_old_layout(self):
        self.assertEqual(broken("    g3.fresh = g3.fit ? data : null;\n", "    window.requestAnimationFrame(() => g3.host === host && g3.fit && fit3d(0));\n"), [False])

    def test_negative_control_a_fit_inside_the_first_tick_sees_meshes_not_yet_drawn(self):
        self.assertEqual(broken("window.requestAnimationFrame(() => fit3d(0))", "fit3d(0)"), [False])

    def test_negative_control_a_tick_of_the_old_simulation_does_not_count_as_the_new_layout(self):
        self.assertEqual(broken("g3.fresh && g3.fresh.nodes.some((node) => Number.isFinite(node.vx))", "g3.fresh"), [False])


if __name__ == "__main__":
    unittest.main()
