from __future__ import annotations

import json
import subprocess

from hub_support import HUB

TEMPLATES = HUB / "templates"
PANELS = TEMPLATES / "panels.js"
HOME = TEMPLATES / "page-home.js"
TAB_KIT = """
const fs = require("fs");
const vm = require("vm");
const [panelsFile, homeFile] = process.argv.slice(1);
const clone = (value) => JSON.parse(JSON.stringify(value));
const settle = () => new Promise((resolve) => setTimeout(resolve, 5));
const keys = (pins) => pins.map((pin) => `${pin.kind}:${pin.id}`);
function hub(value) {
  return {value: clone(value), hostile: false, patches: 0,
    patch(body) {
      this.patches += 1;
      if (this.hostile) {
        this.value = this.value.map((pin, at) => (at ? pin : {...pin, w: (pin.w % 12) + 1}));
      }
      if (JSON.stringify(body.expect) !== JSON.stringify(this.value)) {
        return {status: 409, view: clone(this.value)};
      }
      this.value = clone(body.set);
      return {status: 200, data: clone(this.value)};
    }};
}
function viewStore(server) {
  let saved = clone(server.value);
  let error = "";
  const pending = [];
  const fold = (changes, base) => changes.reduce((value, change) => clone(change(clone(value))), base);
  const store = {
    sent: [],
    get: (path) => clone(fold(pending, saved)),
    set(path) { throw new Error(`${path} holds a list: use update()`); },
    on() {},
    error: () => error,
    update(path, change) {
      store.sent.push(path);
      pending.push(change);
      return new Promise((resolve) => setTimeout(() => resolve(flush()), 0));
    },
  };
  function flush() {
    const changes = pending.splice(0);
    for (let attempt = 1; changes.length; attempt += 1) {
      const answer = server.patch({set: fold(changes, saved), expect: saved});
      saved = answer.status === 200 ? answer.data : answer.view;
      if (answer.status === 200) {
        error = "";
        return true;
      }
      if (attempt === 3) {
        error = "another browser kept changing home.pins; try again";
        return false;
      }
    }
    return true;
  }
  return store;
}
function page(server) {
  const store = viewStore(server);
  const toasts = [];
  const context = vm.createContext({ViewStore: store, labelOf: (key) => key, toast: (title, lines, good) => toasts.push([title, lines.join(" "), good]), tree: {data: null, model: null}, console});
  vm.runInContext(fs.readFileSync(panelsFile, "utf8"), context);
  vm.runInContext(`${fs.readFileSync(homeFile, "utf8")}
globalThis.probe = {homePress, homeUnpin, homeView, Panels};`, context);
  const probe = context.probe;
  probe.homeView.pins = probe.Panels.clean(store.get("home.pins"));
  return {...probe, store, toasts};
}
"""


def node(probe: str, *args: str) -> dict:
    done = subprocess.run(["node", "-e", probe, *args], capture_output=True, text=True, timeout=60, check=False)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-2000:])
    return json.loads(done.stdout)
